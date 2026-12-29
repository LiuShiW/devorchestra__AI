"""工具注册表：角色按名称绑定工具。

所有文件工具只能落在给定的工作区目录内，越界访问直接拒绝，不抛异常。
工具返回值统一为字符串并做长度截断，避免单次输出占满模型上下文。
"""

from collections.abc import Callable
from pathlib import Path

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

MAX_OUTPUT_CHARS = 8000
"""单次工具输出上限，超出部分保留头尾。"""

MAX_WRITE_BYTES = 1_000_000


def truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    """超出上限时保留前 6000 和后 2000 个字符，中间用省略标记代替。"""
    if len(text) <= limit:
        return text
    head, tail = 6000, limit - 6000 - 20
    return f"{text[:head]}\n...[输出已截断]...\n{text[-tail:]}"


def safe_join(root: Path, relative: str) -> Path | None:
    """把相对路径拼到工作区下并校验没有越界；越界返回 None。"""
    try:
        base = root.resolve()
        target = (base / relative).resolve()
        target.relative_to(base)
    except (OSError, ValueError):
        return None
    return target


def _list_files(root: Path, path: str = ".") -> str:
    target = safe_join(root, path)
    if target is None:
        return "[拒绝] 路径超出工作区"
    if not target.exists():
        return "[错误] 路径不存在"
    if target.is_file():
        return path
    lines = []
    # 目录最多列出 200 项，并跳过依赖目录和版本库目录。
    for entry in sorted(target.iterdir())[:200]:
        if entry.name in {"node_modules", ".git", ".venv", "__pycache__"}:
            continue
        rel = entry.relative_to(root).as_posix()
        lines.append(f"{rel}/" if entry.is_dir() else rel)
    return "\n".join(lines) or "(空目录)"


def _read_file(root: Path, path: str) -> str:
    target = safe_join(root, path)
    if target is None:
        return "[拒绝] 路径超出工作区"
    if not target.is_file():
        return "[错误] 文件不存在"
    try:
        # errors="replace" 保证读到二进制或非 UTF-8 内容时也不会崩溃。
        return truncate(target.read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        return f"[错误] 读取失败：{exc}"


def _write_file(root: Path, path: str, content: str) -> str:
    target = safe_join(root, path)
    if target is None:
        return "[拒绝] 路径超出工作区"
    if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
        return "[拒绝] 文件内容超过大小上限"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except OSError as exc:
        return f"[错误] 写入失败：{exc}"
    return f"已写入 {path}（{len(content)} 个字符）"


class _WriteArgs(BaseModel):
    """write_file 的参数。"""

    path: str = Field(description="相对工作区的文件路径")
    content: str = Field(description="文件内容")


def _make_tools(root: Path) -> dict[str, BaseTool]:
    """为指定工作区创建工具实例。"""
    return {
        "list_files": StructuredTool.from_function(
            lambda path=".": _list_files(root, path),
            name="list_files",
            description="列出工作区指定目录下的文件和子目录。",
        ),
        "read_file": StructuredTool.from_function(
            lambda path: _read_file(root, path),
            name="read_file",
            description="读取工作区内一个文本文件的内容。",
        ),
        "write_file": StructuredTool.from_function(
            lambda path, content: _write_file(root, path, content),
            name="write_file",
            description="把文本内容写入工作区内的文件，父目录不存在时自动创建。",
            args_schema=_WriteArgs,
        ),
    }


ToolFactory = Callable[[Path], dict[str, BaseTool]]

TOOL_CATALOG: dict[str, str] = {
    "list_files": "列出工作区文件",
    "read_file": "读取文件",
    "write_file": "写入文件",
    "run_cmd": "在工作区内执行白名单命令",
}
"""可用工具清单。"""


class _CmdArgs(BaseModel):
    """run_cmd 的参数。"""

    command: str = Field(description="要执行的命令，例如 pytest -q")


def bind_tools(names: list[str], root: Path) -> list[BaseTool]:
    """按名称把工具绑定到工作区；遇到未知工具名抛出 ValueError。"""
    from app.services.sandbox import CommandRejected, run_cmd

    async def _run(command: str) -> str:
        """执行命令；被拒绝时把拒绝原因作为输出返回，不抛异常。"""
        try:
            result = await run_cmd(command, root)
        except CommandRejected as exc:
            return str(exc)
        return result.output

    available = {
        "list_files": StructuredTool.from_function(
            lambda path=".": _list_files(root, path),
            name="list_files",
            description="列出工作区指定目录下的文件和子目录。",
        ),
        "read_file": StructuredTool.from_function(
            lambda path: _read_file(root, path),
            name="read_file",
            description="读取工作区内一个文本文件的内容。",
        ),
        "write_file": StructuredTool.from_function(
            lambda path, content: _write_file(root, path, content),
            name="write_file",
            description="把文本内容写入工作区内的文件，父目录不存在时自动创建。",
            args_schema=_WriteArgs,
        ),
        "run_cmd": StructuredTool.from_function(
            _run,
            name="run_cmd",
            description="在工作区内执行一条白名单命令（如 pytest、npm test），返回命令输出。",
            args_schema=_CmdArgs,
        ),
    }
    unknown = [n for n in names if n not in available]
    if unknown:
        raise ValueError(f"未知工具：{', '.join(unknown)}")
    return [available[n] for n in names]
