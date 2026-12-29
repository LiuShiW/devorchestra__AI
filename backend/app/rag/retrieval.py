"""检索：把与问题最相关的片段拼成提示词上下文，失败时降级为截断。"""

import logging

from app.rag import embedder, indexer
from app.rag.chunker import LONG_TEXT_THRESHOLD, chunk_text
from app.rag.store import store

logger = logging.getLogger(__name__)

TOP_K = 5
"""每次检索取最相关的片段数。"""

MAX_CONTEXT_CHARS = 4000
"""拼进提示词的上下文总长度上限。"""

TRUNCATE_CHARS = 2000
"""检索失败时，长文本降级保留的长度。"""


def build_context(user_id: int, project_id: int, documents: dict[str, str], query: str, top_k: int = TOP_K) -> dict:
    """为一次角色执行准备上下文。

    返回 {"text": 拼好的上下文, "hits": 命中片段及得分, "degraded": 是否发生降级}。
    短文本整段保留；长文本只取与 ``query`` 最相关的片段。索引或检索出错时降级为截断，不抛异常。
    """
    short = {key: text for key, text in documents.items() if len(text or "") <= LONG_TEXT_THRESHOLD}
    long = {key: text for key, text in documents.items() if len(text or "") > LONG_TEXT_THRESHOLD}
    parts: list[str] = []
    for key, text in short.items():
        parts.append(f"[{key}]\n{text}")
    try:
        if long:
            indexer.index_documents(user_id, project_id, long)
            hits = store.search(indexer.scope_for(user_id, project_id), embedder.embed([query])[0], top_k)
        else:
            hits = []
    except Exception:
        # 检索失败不能让运行中断：记录后降级为截断。
        logger.exception("检索失败，降级为截断：project_id=%s", project_id)
        for key, text in long.items():
            parts.append(f"[{key}]\n{text[:TRUNCATE_CHARS]}…")
        return {"text": _join(parts), "hits": [], "degraded": True}

    for key, piece, _score in hits:
        parts.append(f"[{key}]\n{piece}")
    return {"text": _join(parts), "hits": [{"key": key, "score": score} for key, _p, score in hits], "degraded": False}


def _join(parts: list[str]) -> str:
    """拼接并限制总长度，超出时保留前面的部分。"""
    text = "\n\n".join(parts)
    return text if len(text) <= MAX_CONTEXT_CHARS else text[:MAX_CONTEXT_CHARS] + "…"
