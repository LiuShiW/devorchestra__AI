"""检查点存储：让人工介入可以暂停，并让中断的运行能够续跑。

每个运行一个 thread_id，恢复时用同一个 thread_id 就能接着上次的对话状态继续。
"""

from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver

from app.core.config import get_settings

_sqlite_saver_cache: dict[str, "AsyncSqliteSaver"] = {}


def build_checkpointer() -> BaseCheckpointSaver:
    """按配置创建检查点存储：有数据目录时落盘到 SQLite，否则放内存（重启即丢）。"""
    settings = get_settings()
    try:
        # 延迟导入：没装 sqlite 支持包时退回内存实现。
        import aiosqlite
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    except ImportError:
        return MemorySaver()
    path = Path(settings.DATA_DIR) / "checkpoints.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    cached = _sqlite_saver_cache.get(str(path))
    if cached is None:
        # 直接传入连接对象；from_conn_string 返回的是异步上下文管理器，不适合常驻使用。
        cached = AsyncSqliteSaver(aiosqlite.connect(str(path)))
        _sqlite_saver_cache[str(path)] = cached
    return cached


def reset_checkpointer() -> None:
    """关闭并清空缓存的检查点存储（测试时切换数据目录用）。"""
    global _sqlite_saver_cache
    for saver in _sqlite_saver_cache.values():
        close = getattr(saver, "close", None)
        if close:
            close()
    _sqlite_saver_cache = {}
