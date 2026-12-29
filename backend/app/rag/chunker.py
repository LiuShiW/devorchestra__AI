"""文本切片：把长文本切成带重叠的小段，便于建向量索引。"""

CHUNK_SIZE = 500
"""每片大约包含的字符数。"""

CHUNK_OVERLAP = 100
"""相邻两片重叠的字符数，避免把一句话从中间切断后丢失上下文。"""

LONG_TEXT_THRESHOLD = 3000
"""超过这个长度的内容才切片建索引，短的直接整段放进提示词。"""


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """按字符数切片，优先在段落边界断开。

    先用换行把文本分成段落，再把段落拼成不超过 ``size`` 的片段；单个段落超长时才按固定长度硬切。
    每片的开头重复上一片末尾 ``overlap`` 个字符。
    """
    if size <= 0:
        raise ValueError("切片长度必须大于 0")
    overlap = max(0, min(overlap, size - 1))
    text = (text or "").strip()
    if len(text) <= size:
        return [text] if text else []

    pieces: list[str] = []
    current = ""
    for paragraph in text.split("\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        while len(paragraph) > size:
            # 单段超长：按固定长度硬切。
            pieces.append(paragraph[:size])
            paragraph = paragraph[size - overlap :]
        if current and len(current) + len(paragraph) + 1 > size:
            pieces.append(current)
            current = current[-overlap:] + "\n" + paragraph if overlap else paragraph
        else:
            current = f"{current}\n{paragraph}" if current else paragraph
    if current.strip():
        pieces.append(current)
    return [p for p in (piece.strip() for piece in pieces) if p]
