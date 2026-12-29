"""RAG 测试：切片、索引复用、按范围隔离、降级为截断，以及运行时接入 {{context.rag}}。"""

import numpy as np
import pytest

from app.rag import embedder, retrieval
from app.rag.chunker import chunk_text
from app.rag.store import fingerprint, store
from app.rag.retrieval import build_context
from tests.test_stream import _definition, _parse_sse, _stream  # noqa: F401
from tests.test_workflow import _project, _role, scripted  # noqa: F401 - 夹具需要在本模块注册

pytestmark = pytest.mark.asyncio


class FakeEmbedder:
    """按字符出现的汉字做向量的假模型：内容相近的文本向量相近，不下载真实模型。"""

    vocab = "一二三四五六七八九十零需求架构开发评审测试登录用户支付订单数据库接口缓存日志权限文档部署性能"

    def embed(self, texts):
        rows = []
        for text in texts:
            vector = [float(text.count(char)) for char in self.vocab]
            rows.append(np.array(vector))
        return rows


@pytest.fixture
def fake_embedder():
    """替换真实嵌入模型，并在结束后清空索引。"""
    previous = embedder._embedder
    embedder.set_embedder(FakeEmbedder())
    store.clear()
    yield FakeEmbedder
    store.clear()
    embedder.set_embedder(previous)


def test_chunk_text_keeps_overlap_and_paragraphs() -> None:
    """长文本按段落拼成不超过上限的片段，相邻片段有重叠；短文本原样返回。"""
    paragraphs = [f"第{i}段" + "需求" * 60 for i in range(20)]
    chunks = chunk_text("\n".join(paragraphs), size=200, overlap=20)
    assert all(0 < len(c) <= 200 for c in chunks)
    assert len(chunks) > 1
    assert chunks[1].startswith(chunks[0][-20:])
    assert chunk_text("短文本", size=500) == ["短文本"]
    assert chunk_text("", size=500) == []
    with pytest.raises(ValueError):
        chunk_text("x", size=0)


def test_single_long_paragraph_is_split_hard() -> None:
    """单个段落超过上限时按固定长度硬切，不丢内容。"""
    chunks = chunk_text("架构" * 400, size=300, overlap=0)
    assert [len(c) for c in chunks] == [300, 300, 200]


async def test_index_reused_when_content_unchanged(fake_embedder) -> None:
    """内容没变时不重新计算向量；内容变了才重建。"""
    docs = {"a": "需求" * 2000}
    assert retrieval.indexer.index_documents(1, 10, docs) > 0
    assert store.build("1:10", list(store._index["1:10"][2])) is False
    assert store.build("1:10", [("a#0", "架构" * 500)]) is True


def test_fingerprint_ignores_order() -> None:
    """文档顺序不同但内容相同时指纹一致。"""
    assert fingerprint([("a", "1"), ("b", "2")]) == fingerprint([("b", "2"), ("a", "1")])
    assert fingerprint([("a", "1")]) != fingerprint([("a", "2")])


async def test_search_returns_most_relevant_and_is_isolated(fake_embedder) -> None:
    """检索命中最相关的片段；不同用户/项目的索引互不可见。"""
    memory = {
        "login": "用户登录权限" * 600,
        "payment": "支付订单数据库" * 500,
    }
    retrieval.indexer.index_documents(1, 10, memory)
    retrieval.indexer.index_documents(2, 10, {"other": "部署性能" * 400})
    hits = store.search("1:10", fake_embedder().embed(["登录权限"])[0], 2)
    assert hits[0][0].startswith("login#")
    assert 0 <= hits[0][2] <= 1
    assert store.search("1:11", [1.0], 2) == []


async def test_build_context_keeps_short_and_retrieves_long(fake_embedder) -> None:
    """短文本整段保留；长文本只取与问题最相关的片段。"""
    documents = {"note": "很短的说明", "payment": "支付订单数据库" * 500, "login": "用户登录权限" * 600}
    result = build_context(1, 10, documents, "怎么做登录")
    assert result["degraded"] is False
    assert "[note]\n很短的说明" in result["text"]
    assert result["hits"] and result["hits"][0]["key"].startswith("login#")
    assert "[payment#0]" not in result["text"]
    assert len(result["text"]) <= retrieval.MAX_CONTEXT_CHARS + 1


async def test_build_context_degrades_to_truncation(fake_embedder, monkeypatch) -> None:
    """索引出错时不抛异常，长文本截断后照常返回，并标记发生了降级。"""

    def broken(*args, **kwargs):
        raise RuntimeError("向量库不可用")

    monkeypatch.setattr(retrieval.indexer, "index_documents", broken)
    result = build_context(1, 10, {"long": "内容" * 2000}, "查询")
    assert result["degraded"] is True and result["hits"] == []
    assert result["text"].startswith("[long]\n" + "内容" * 1000)


def test_embed_skips_model_for_empty_input() -> None:
    """空输入不调用嵌入模型。"""
    assert embedder.embed([]) == []


async def test_run_injects_rag_context(client, token, scripted, fake_embedder) -> None:
    """运行前检索本项目以前的记录，内容进入 {{context.rag}}，并推送 retrieval 事件。"""
    scripted.replies = {"pm": "需求已澄清", "dev": "开发完成"}
    pm = await _role(client, token, "pm", prompt="pm|历史：{{context.rag}}\n请回复。")
    dev = await _role(client, token, "dev")
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": await _definition(pm, dev)}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)

    # 第一次运行：还没有历史记录，上下文为空。
    first = (await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers={"Authorization": f"Bearer {token}"})).json()
    assert first["status"] == "completed"
    assert "历史：\n请回复。" in scripted.prompts[0]
    events = await _stream(client, f"/api/workflows/runs/{first['id']}/events", {"Authorization": f"Bearer {token}"})
    kinds = [k for k, _ in events]
    assert kinds.index("run_started") < kinds.index("retrieval") < kinds.index("node_started")
    assert {k: v for k, v in events[kinds.index("retrieval")][1].items() if k in ("hits", "degraded")} == {"hits": [], "degraded": False}

    # 第二次运行：第一次的记录很短，整段进入上下文。
    second = (await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf, "input": "第二次"}, headers={"Authorization": f"Bearer {token}"})).json()
    assert second["status"] == "completed"
    prompt = next((p for p in scripted.prompts if p.startswith("pm|") and "run-1" in p), None)
    assert prompt is not None, {"first": first, "second": second, "prompts": scripted.prompts}
    assert "[run-1]" in prompt and "pm：需求已澄清" in prompt and "dev：开发完成" in prompt
    assert "历史：\n请回复。" not in prompt


def test_store_scope_is_per_project(fake_embedder) -> None:
    """不同范围各自建索引，清空后需要重建。"""
    store.build("a", [("x", "需求")])
    store.build("b", [("y", "架构")])
    store.drop("a")
    assert store.search("a", [1.0]) == []
    assert store.search("b", fake_embedder().embed(["架构"])[0])[0][0] == "y"
