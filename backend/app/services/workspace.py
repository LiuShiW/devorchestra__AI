"""项目工作区：目录布局、ZIP 导入导出、文件读写。

每个项目的工作区固定在 ``DATA_DIR/workspaces/<project_id>/``。
所有路径都经 ``safe_join`` 解析，越界一律返回错误而不是抛异常。
"""

import io
import zipfile
from pathlib import Path

from app.agents.tools import MAX_OUTPUT_CHARS, MAX_WRITE_BYTES, safe_join, truncate
from app.core.config import get_settings

MAX_ZIP_ENTRIES = 2000
"""压缩包内最多允许的文件数。"""

SKIP_DIRS = {"node_modules", ".git", ".venv", "__pycache__"}
"""导出时跳过的目录。"""

UPLOAD_BLOCKED = {".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".msi", ".vbs"}
"""导入时拒绝的可执行文件扩展名。"""


class WorkspaceError(ValueError):
    """工作区操作失败；消息可直接回给调用方。"""

    def __init__(self, reason: str):
        super().__init__(f"[拒绝] {reason}")


def workspace_root(project_id: int) -> Path:
    """返回项目工作区根目录，不存在时创建。"""
    root = Path(get_settings().DATA_DIR) / "workspaces" / str(project_id)
    root.mkdir(parents=True, exist_ok=True)
    return root


def import_zip(project_id: int, data: bytes) -> int:
    """把 ZIP 解压到工作区，返回写入的文件数。

    校验：压缩包大小、解压后总大小、文件数、路径穿越、可执行文件。
    任一校验失败都不会写入任何文件（先全部检查再落盘）。
    """
    settings = get_settings()
    if len(data) > settings.MAX_ZIP_BYTES:
        raise WorkspaceError("压缩包超过大小上限")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError) as exc:
        raise WorkspaceError(f"无法读取压缩包：{exc}") from exc
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise WorkspaceError("压缩包内文件数量超过上限")
    total = sum(i.file_size for i in infos)
    if total > settings.MAX_UNPACKED_BYTES:
        raise WorkspaceError("解压后的大小超过上限")
    root = workspace_root(project_id)
    plan: list[tuple[zipfile.ZipInfo, Path]] = []
    for info in infos:
        if info.is_dir():
            continue
        target = safe_join(root, info.filename)
        if target is None:
            raise WorkspaceError(f"压缩包内路径越界：{info.filename}")
        if target.suffix.lower() in UPLOAD_BLOCKED:
            raise WorkspaceError(f"不允许导入可执行文件：{info.filename}")
        plan.append((info, target))
    for info, target in plan:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(info))
    return len(plan)


def export_zip(project_id: int, subdir: str = "") -> bytes:
    """把整个工作区或其子目录打包成 ZIP 返回。"""
    root = workspace_root(project_id)
    base = safe_join(root, subdir) if subdir else root
    if base is None:
        raise WorkspaceError("路径超出工作区")
    if not base.exists():
        raise WorkspaceError("目录不存在")
    buffer = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(base.rglob("*")):
            if not path.is_file() or SKIP_DIRS & set(path.relative_to(root).parts):
                continue
            if path.stat().st_size > MAX_WRITE_BYTES:
                continue
            archive.write(path, path.relative_to(base).as_posix())
            count += 1
            if count >= MAX_ZIP_ENTRIES:
                break
    return buffer.getvalue()


def list_files(project_id: int, path: str = "") -> str:
    """列出目录内容；文件返回其相对路径。"""
    root = workspace_root(project_id)
    target = safe_join(root, path) if path else root
    if target is None:
        raise WorkspaceError("路径超出工作区")
    if not target.exists():
        raise WorkspaceError("路径不存在")
    if target.is_file():
        return path
    lines = []
    for entry in sorted(target.iterdir())[:200]:
        if entry.name in SKIP_DIRS:
            continue
        rel = entry.relative_to(root).as_posix()
        lines.append(f"{rel}/" if entry.is_dir() else rel)
    return "\n".join(lines) or "(空目录)"


def read_file(project_id: int, path: str) -> str:
    """读取工作区内的文本文件。"""
    root = workspace_root(project_id)
    target = safe_join(root, path)
    if target is None:
        raise WorkspaceError("路径超出工作区")
    if not target.is_file():
        raise WorkspaceError("文件不存在")
    try:
        return truncate(target.read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        raise WorkspaceError(f"读取失败：{exc}") from exc


def write_file(project_id: int, path: str, content: str) -> None:
    """把文本写入工作区内的文件，父目录不存在时自动创建。"""
    root = workspace_root(project_id)
    target = safe_join(root, path)
    if target is None:
        raise WorkspaceError("路径超出工作区")
    if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
        raise WorkspaceError("文件内容超过大小上限")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise WorkspaceError(f"写入失败：{exc}") from exc
