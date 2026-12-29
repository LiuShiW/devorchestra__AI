"""向量库：第一版用进程内的 numpy 实现，接口保持与后续可切换后端一致。

向量索引是可重建的派生数据，SQLite 里的原文才是事实来源，所以这里不持久化：
进程重启后按内容指纹自动重建。
"""

import hashlib
import threading

import numpy as np


def fingerprint(docs: list[tuple[str, str]]) -> str:
    """文档集合的内容指纹；文档没变就不需要重建索引。"""
    digest = hashlib.sha256()
    for key, text in sorted(docs):
        digest.update(key.encode("utf-8"))
        digest.update(b"\0")
        digest.update(text.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


class VectorStore:
    """内存向量索引：按内容指纹缓存，同样内容不重复计算向量。"""

    def __init__(self) -> None:
        self._index: dict[str, tuple[str, np.ndarray, list[tuple[str, str]]]] = {}
        self._lock = threading.Lock()

    def build(self, scope: str, docs: list[tuple[str, str]]) -> bool:
        """为某个范围建索引，返回是否（重新）计算了向量。

        ``docs`` 是 (片段标识, 片段文本) 列表；内容指纹与已有索引一致时直接复用。
        """
        from app.rag import embedder

        mark = fingerprint(docs)
        with self._lock:
            cached = self._index.get(scope)
            if cached and cached[0] == mark:
                return False
        vectors = np.array(embedder.embed([text for _, text in docs]), dtype=np.float32) if docs else np.zeros((0, 1), np.float32)
        if len(vectors):
            vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
        with self._lock:
            self._index[scope] = (mark, vectors, list(docs))
        return True

    def search(self, scope: str, query_vector: list[float], top_k: int = 5) -> list[tuple[str, str, float]]:
        """按余弦相似度返回最相关的片段：(标识, 文本, 得分)。"""
        with self._lock:
            cached = self._index.get(scope)
        if cached is None or not len(cached[1]):
            return []
        mark, vectors, docs = cached
        query = np.array(query_vector, dtype=np.float32)
        query /= max(float(np.linalg.norm(query)), 1e-12)
        scores = vectors @ query
        order = np.argsort(-scores)[:top_k]
        return [(docs[i][0], docs[i][1], float(scores[i])) for i in order]

    def drop(self, scope: str) -> None:
        """删除某个范围的索引。"""
        with self._lock:
            self._index.pop(scope, None)

    def clear(self) -> None:
        """清空全部索引。"""
        with self._lock:
            self._index.clear()


store = VectorStore()
"""进程内唯一的向量索引。"""
