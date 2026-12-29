"""命令沙箱：在项目工作区内执行白名单命令。

安全约定：

* ``run_cmd`` 把整条命令按 ``&& || ; |`` 拆段，逐段取首词查白名单；
* 再拦危险参数（``python -c``、``node -e``、``find -delete`` 等）和危险 git 子命令；
* 命令在子进程中执行，工作目录固定为工作区，设置超时；
* 输出超过 ``MAX_CMD_CHARS`` 时保留头尾，避免单次调用占满模型上下文。
"""

import asyncio
import re
import shlex
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app.agents.tools import truncate
from app.core.config import get_settings

ALLOWED_COMMANDS: frozenset[str] = frozenset(
    {
        "pytest",
        "python",
        "pip",
        "npm",
        "npx",
        "pnpm",
        "yarn",
        "node",
        "make",
        "mkdir",
        "cp",
        "mv",
        "touch",
        "cat",
        "echo",
        "head",
        "tail",
        "grep",
        "rg",
        "ls",
        "pwd",
        "cd",
        "git",
    }
)
"""命令白名单。删除类命令（rm / del / rmdir）永远不加。"""

DANGEROUS_FLAGS: tuple[tuple[str, str], ...] = (
    ("python", "-c"),
    ("python", "-m"),
    ("python3", "-c"),
    ("python3", "-m"),
    ("node", "-e"),
    ("node", "-p"),
    ("npx", "-c"),
    ("find", "-delete"),
    ("find", "-exec"),
    ("pip", "install"),
    ("pip", "uninstall"),
    ("npm", "install"),
    ("npx", "-y"),
)
"""禁止的「命令 + 参数」组合：能运行任意代码、联网装包或批量删文件的都不放行。"""

DANGEROUS_GIT_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "clean",
        "checkout",
        "reset",
        "restore",
        "push",
        "pull",
        "fetch",
        "clone",
        "gc",
        "prune",
        "remote",
        "config",
        "submodule",
    }
)
"""禁止的 git 子命令：会破坏工作区、改动仓库历史或访问网络。"""

_SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")

_REDIRECT_RE = re.compile(r"(?:^|\s)(?:>>?|<)(?:&\S+)?(\s|$)")


class CommandRejected(ValueError):
    """命令未通过白名单或安全校验；消息以「[拒绝]」开头，直接回给模型。"""

    def __init__(self, reason: str):
        super().__init__(f"[拒绝] {reason}")


def split_command(command: str) -> list[str]:
    """按 ``&& || ; |`` 把整条命令拆成段，去掉空段。"""
    return [s.strip() for s in _SEGMENT_SPLIT.split(command) if s.strip()]


def check_command(command: str) -> None:
    """校验整条命令；不通过时抛出 CommandRejected。"""
    if _REDIRECT_RE.search(command):
        raise CommandRejected("不允许使用输入输出重定向，请改用文件工具读写文件")
    segments = split_command(command)
    if not segments:
        raise CommandRejected("命令为空")
    if any(part.split("/")[-1].split("\\")[-1] == ".." or ".." in part for part in command.split()):
        raise CommandRejected("命令中不允许出现上级目录引用（..）")
    for segment in segments:
        try:
            words = shlex.split(segment, posix=False)
        except ValueError as exc:
            raise CommandRejected(f"命令无法解析：{exc}") from exc
        if not words:
            continue
        name = Path(words[0]).name.lower()
        # 去掉 Windows 可执行文件的扩展名，python.exe 与 python 同等对待。
        if name.endswith(".exe"):
            name = name[: -len(".exe")]
        flags = {w.lower() for w in words[1:]}
        if name not in ALLOWED_COMMANDS:
            raise CommandRejected(f"命令不在白名单内：{name}")
        for tool, flag in DANGEROUS_FLAGS:
            if name == tool and flag in flags:
                raise CommandRejected(f"不允许的参数：{name} {flag}")
        if name == "git":
            sub = next((w for w in words[1:] if not w.startswith("-")), None)
            if sub is not None and sub.lower() in DANGEROUS_GIT_SUBCOMMANDS:
                raise CommandRejected(f"不允许的 git 子命令：{sub}")


def _decode(raw: bytes) -> str:
    """容错解码：Windows 下命令输出多为 GBK，依次尝试 UTF-8、系统编码、GB18030。"""
    candidates = ["utf-8", sys.getdefaultencoding(), "gb18030"]
    for encoding in candidates:
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


@dataclass
class CmdResult:
    """命令执行结果。"""

    ok: bool
    output: str
    duration: float


async def run_cmd(command: str, cwd: Path) -> CmdResult:
    """在工作区内执行命令，返回合并后的输出。"""
    check_command(command)
    settings = get_settings()
    started = time.monotonic()
    # 经白名单校验后按分隔符拼回整条命令，交给系统 shell 执行，保留管道和 && 语义。
    shell_args = _shell_invocation(command)
    try:
        proc = await asyncio.create_subprocess_exec(  # noqa: S603 - 已通过白名单校验
            *shell_args,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
        )
    except (FileNotFoundError, PermissionError, OSError) as exc:
        return CmdResult(ok=False, output=f"[错误] 无法启动命令：{exc}", duration=0.0)
    try:
        raw, _ = await asyncio.wait_for(proc.communicate(), timeout=settings.CMD_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return CmdResult(ok=False, output="[错误] 命令执行超时", duration=float(settings.CMD_TIMEOUT_SECONDS))
    output = _decode(raw)
    if not output.strip():
        output = "(无输出)"
    return CmdResult(
        ok=proc.returncode == 0,
        output=truncate(output, settings.MAX_CMD_CHARS),
        duration=round(time.monotonic() - started, 3),
    )


def _shell_invocation(command: str) -> list[str]:
    """按平台返回启动 shell 所需的参数。"""
    if sys.platform == "win32":
        return ["cmd", "/c", command]
    return ["/bin/sh", "-c", command]
