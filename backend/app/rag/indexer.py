"""索引：把长文本切片后建入向量库。"""

from app.rag import embedder
from app.rag.chunker import LONG_TEXT_THRESHOLD, chunk_text
from app.rag.store import store


def scope_for(user_id: int, project_id: int) -> str:
    """索引范围按用户和项目隔离，互不可见。"""
    return f"{user_id}:{project_id}"


def index_documents(user_id: int, project_id: int, documents: dict[str, str]) -> int:
    """为项目里超过阈值的长文本建索引，返回切片数量。

    ``documents`` 是 {标识: 文本}。短文本不建索引（检索时整段直接保留），内容没变时不重复计算向量。
    """
    docs: list[tuple[str, str]] = []
    for key, text in sorted(documents.items()):
        if len(text or "") > LONG_TEXT_THRESHOLD:
            for i, piece in enumerate(chunk_text(text)):
                docs.append((f"{key}#{i}", piece))
    store.build(scope_for(user_id, project_id), docs)
    return len(docs)


def needs_index(text: str) -> bool:
    """文本是否长到需要切片。"""
    return len(text or "") > LONG_TEXT_THRESHOLD
