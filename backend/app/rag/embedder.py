"""文本嵌入：进程内只初始化一次模型，测试里可以替换成假实现。"""

from threading import Lock

from app.core.config import get_settings

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
"""中文效果较好的小模型，首次使用时会下载。"""

_embedder = None
_lock = Lock()


def get_embedder():
    """返回进程级单例；模型初始化是秒级开销，禁止每次检索都重建。"""
    global _embedder
    with _lock:
        if _embedder is None:
            from fastembed import TextEmbedding

            _embedder = TextEmbedding(model_name=MODEL_NAME, cache_dir=str(_cache_dir()))
        return _embedder


def set_embedder(embedder) -> None:
    """替换嵌入实现（测试用假模型，或换别的模型）。"""
    global _embedder
    with _lock:
        _embedder = embedder


def reset_embedder() -> None:
    """清空单例，下次使用时重新初始化。"""
    set_embedder(None)


def embed(texts: list[str]) -> list[list[float]]:
    """把若干文本转成向量；空输入直接返回空列表，不调用模型。"""
    if not texts:
        return []
    return [vector.tolist() for vector in get_embedder().embed(texts)]


def _cache_dir():
    """模型文件放在数据目录下，避免写到用户主目录。"""
    from pathlib import Path

    path = Path(get_settings().DATA_DIR) / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path
