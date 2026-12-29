"""SSE 推送测试：事件总线重放、流式运行、断线续传、令牌鉴权与归属校验。"""

import asyncio
import json

import pytest

from app.core.events import MAX_BUFFERED_EVENTS, TERMINAL_EVENTS, bus, event_stream
from tests.test_workflow import _project, _role, scripted  # noqa: F401 - 夹具需要在本模块注册

pytestmark = pytest.mark.asyncio


def _parse_sse(lines) -> list[tuple[str, dict]]:
    """把 SSE 文本行解析成 (事件类型, 数据) 列表，忽略保活注释。"""
    events, kind, data = [], None, None
    for line in lines:
        line = line.rstrip("\n")
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            kind = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data = json.loads(line[len("data:") :].strip())
        elif not line and kind is not None:
            events.append((kind, data))
            kind, data = None, None
    return events


async def _stream(client, url, headers=None):
    """读取一条 SSE 流直到服务端结束，返回解析后的事件。"""
    async with client.stream("GET", url, headers=headers or {}) as response:
        assert response.status_code == 200, await response.aread()
        assert response.headers["content-type"].startswith("text/event-stream")
        return _parse_sse([line async for line in response.aiter_lines()])


async def _definition(*role_ids):
    """把若干角色串成一条链。"""
    nodes = [{"id": f"n{i}", "type": "role", "role_id": r} for i, r in enumerate(role_ids)]
    for i in range(len(nodes) - 1):
        nodes[i]["next"] = nodes[i + 1]["id"]
    return {"start": "n0", "nodes": nodes}


async def test_bus_replays_events_after_last_id() -> None:
    """订阅时补发历史事件；带 Last-Event-ID 只补发其后的事件；事件编号递增。"""
    local = bus.__class__()
    for i in range(5):
        local.publish(7, "turn", content=str(i))
    live = local.subscribe(7, after=0)
    events = [await live.get() for _ in range(5)]
    assert [e.seq for e in events] == [1, 2, 3, 4, 5]
    queue = local.subscribe(7, after=3)
    replayed = [queue.get_nowait(), queue.get_nowait()]
    assert [e.seq for e in replayed] == [4, 5]
    assert queue.empty()
    assert "run_finished" in TERMINAL_EVENTS and "run_interrupted" not in TERMINAL_EVENTS


async def test_bus_buffer_is_bounded() -> None:
    """单次运行保留的事件数有上限，超出后丢弃最早的，编号保持递增。"""
    local = bus.__class__()
    for _ in range(MAX_BUFFERED_EVENTS + 10):
        local.publish(1, "turn")
    buffer = local._buffers[1]
    assert len(buffer) == MAX_BUFFERED_EVENTS
    assert buffer[0].seq == 11 and buffer[-1].seq == MAX_BUFFERED_EVENTS + 10


async def test_stream_run_pushes_progress(client, token, scripted) -> None:
    """stream 模式下接口立即返回，事件流按顺序推送各阶段，结束后运行记录完整。"""
    scripted.replies = {"pm": "需求已澄清", "dev": "开发完成"}
    pm, dev = await _role(client, token, "pm"), await _role(client, token, "dev")
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": await _definition(pm, dev)}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)
    run = await client.post(
        "/api/workflows/runs",
        json={"project_id": project, "workflow_id": wf, "stream": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    assert run.json()["status"] in {"pending", "running"}

    events = await _stream(client, f"/api/workflows/runs/{run_id}/events", {"Authorization": f"Bearer {token}"})
    kinds = [k for k, _ in events]
    assert kinds[0] == "run_started"
    assert kinds[-1] == "run_finished"
    assert events[-1][1]["status"] == "completed"
    turns = [d for k, d in events if k == "turn"]
    assert [t["role"] for t in turns] == ["pm", "dev"]
    # 每个角色节点开始时都有 node_started，且带角色名。
    starts = [d for k, d in events if k == "node_started"]
    assert [s["role"] for s in starts] == ["pm", "dev"]
    # 所有事件的 run_id 一致，seq 递增。
    assert all(d["run_id"] == run_id for _, d in events)
    assert [d["seq"] for _, d in events] == sorted(d["seq"] for _, d in events)

    # 流结束后运行记录已经落库。
    final = await client.get(f"/api/workflows/runs/{run_id}", headers={"Authorization": f"Bearer {token}"})
    assert final.json()["status"] == "completed"
    assert [t["role"] for t in final.json()["turns"]] == ["pm", "dev"]


async def test_reconnect_skips_delivered_events(client, token, scripted) -> None:
    """断线重连时带 Last-Event-ID，只收到之后的事件；令牌可放在查询参数里。"""
    scripted.replies = {"pm": "完成"}
    pm = await _role(client, token, "pm")
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": await _definition(pm)}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)
    run = await client.post(
        "/api/workflows/runs",
        json={"project_id": project, "workflow_id": wf},
        headers={"Authorization": f"Bearer {token}"},
    )
    run_id = run.json()["id"]
    assert run.json()["status"] == "completed"

    # 先读完整个流，记下第一条事件的编号。
    first = await _stream(client, f"/api/workflows/runs/{run_id}/events?token={token}")
    assert [k for k, _ in first] == ["run_started", "retrieval", "node_started", "turn", "run_finished"], first
    # 从第二条开始重放：第一条不再出现。
    rest = await _stream(
        client,
        f"/api/workflows/runs/{run_id}/events?token={token}",
        {"Last-Event-ID": str(first[0][1]["seq"])},
    )
    assert [k for k, _ in rest] == ["retrieval", "node_started", "turn", "run_finished"]
    assert rest[0][1]["seq"] == first[1][1]["seq"]


async def test_interrupted_run_keeps_stream_open_until_resume(client, token, scripted) -> None:
    """人工介入时推送 run_interrupted 且流不结束；续跑后推送后续事件并结束。"""
    scripted.replies = {"dev": "初版完成", "reviewer": "评审通过"}
    dev, reviewer = await _role(client, token, "dev"), await _role(client, token, "reviewer")
    definition = {
        "start": "d",
        "nodes": [
            {"id": "d", "type": "role", "role_id": dev, "next": "h"},
            {"id": "h", "type": "human", "prompt": "是否继续评审？", "next": "r"},
            {"id": "r", "type": "role", "role_id": reviewer},
        ],
    }
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": definition}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)
    run = await client.post(
        "/api/workflows/runs",
        json={"project_id": project, "workflow_id": wf, "stream": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    run_id = run.json()["id"]

    # 暂停后事件流里有 run_interrupted，但流不会因此结束：没有后续事件时只会等下一次事件（这里用超时证明它还在等）。
    await asyncio.sleep(0.1)
    paused = [e.type for e in bus._buffers[run_id]]
    assert paused == ["run_started", "retrieval", "node_started", "turn", "run_interrupted"]
    assert (await client.get(f"/api/workflows/runs/{run_id}", headers={"Authorization": f"Bearer {token}"})).json()["status"] == "interrupted"
    stream = event_stream(run_id, bus.subscribe(run_id), heartbeat=0.01)
    frames = []
    for _ in range(5):
        chunk = await asyncio.wait_for(stream.__anext__(), 1)
        if not chunk.startswith(":"):
            frames.append(_parse_sse(chunk.splitlines()))
    assert [f[0][0] for f in frames] == ["run_started", "retrieval", "node_started", "turn", "run_interrupted"]
    # 这 5 条发完后只剩保活，不会再有事件。
    assert (await asyncio.wait_for(stream.__anext__(), 1)).startswith(":")

    resumed = await client.post(
        f"/api/workflows/runs/{run_id}/resume", json={"input": "继续", "stream": True}, headers={"Authorization": f"Bearer {token}"}
    )
    assert resumed.status_code == 200, resumed.text
    # 续跑后重放全部事件：暂停之后是第二次 run_started（resumed 为真），然后是用户输入和评审发言，最后结束。
    events = await _stream(client, f"/api/workflows/runs/{run_id}/events", {"Authorization": f"Bearer {token}"})
    kinds = [k for k, _ in events]
    restart = [i for i, k in enumerate(kinds) if k == "run_started"][-1]
    assert restart > kinds.index("run_interrupted")
    assert events[restart][1]["resumed"] is True
    roles = [d["role"] for k, d in events if k == "turn"]
    assert roles == ["dev", "user", "reviewer"]
    assert kinds[-1] == "run_finished"


async def test_stream_requires_owner(client, token, scripted) -> None:
    """不带令牌返回 401；看不到别人运行的事件（404）；不存在的运行返回 404。"""
    assert (await client.get("/api/workflows/runs/1/events")).status_code == 401
    scripted.replies = {"pm": "完成"}
    pm = await _role(client, token, "pm")
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": await _definition(pm)}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)
    run_id = (await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers={"Authorization": f"Bearer {token}"})).json()["id"]

    other = (await client.post("/api/auth/register", json={"username": "bob", "password": "secret-password"})).json()["access_token"]
    foreign = await client.get(f"/api/workflows/runs/{run_id}/events", headers={"Authorization": f"Bearer {other}"})
    assert foreign.status_code == 404
    missing = await client.get("/api/workflows/runs/999999/events", headers={"Authorization": f"Bearer {token}"})
    assert missing.status_code == 404


async def test_events_survive_restart(client, token, scripted) -> None:
    """事件写入了数据库：清空内存（模拟服务重启）后仍能完整重放，并能按编号续传。"""
    scripted.replies = {"pm": "需求澄清", "dev": "开发完成"}
    pm, dev = await _role(client, token, "pm"), await _role(client, token, "dev")
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": await _definition(pm, dev)}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)
    run_id = (await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    before = await _stream(client, f"/api/workflows/runs/{run_id}/events", {"Authorization": f"Bearer {token}"})
    diag = {"before": before, "buffer": [(e.type, e.seq) for e in bus._buffers.get(run_id, [])],
            "run": (await client.get(f"/api/workflows/runs/{run_id}", headers={"Authorization": f"Bearer {token}"})).json()}
    bus.clear()
    assert bus.buffered_seqs(run_id) == set()

    after_restart = await _stream(client, f"/api/workflows/runs/{run_id}/events", {"Authorization": f"Bearer {token}"})
    assert after_restart == before, {"diag": diag, "after": after_restart}
    assert [k for k, _ in after_restart] == ["run_started", "retrieval", "node_started", "turn", "node_started", "turn", "run_finished"]

    # 编号续传同样基于数据库里的事件。
    tail = await _stream(client, f"/api/workflows/runs/{run_id}/events", {"Authorization": f"Bearer {token}", "Last-Event-ID": "3"})
    assert [d["seq"] for _, d in tail] == [4, 5, 6, 7]


async def test_resume_after_restart_continues_sequence(client, token, scripted) -> None:
    """重启后续跑：新事件编号接着数据库里最后一条往下排，不与旧事件重复。"""
    scripted.replies = {"dev": "初版完成", "reviewer": "评审通过"}
    dev, reviewer = await _role(client, token, "dev"), await _role(client, token, "reviewer")
    definition = {"start": "d", "nodes": [
        {"id": "d", "type": "role", "role_id": dev, "next": "h"},
        {"id": "h", "type": "human", "prompt": "是否继续？", "next": "r"},
        {"id": "r", "type": "role", "role_id": reviewer}]}
    wf = (await client.post("/api/workflows", json={"name": "流程", "definition": definition}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    project = await _project(client, token)
    run_id = (await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers={"Authorization": f"Bearer {token}"})).json()["id"]
    bus.clear()
    resumed = await client.post(f"/api/workflows/runs/{run_id}/resume", json={"input": "继续"}, headers={"Authorization": f"Bearer {token}"})
    assert resumed.json()["status"] == "completed"
    events = await _stream(client, f"/api/workflows/runs/{run_id}/events", {"Authorization": f"Bearer {token}"})
    seqs = [d["seq"] for _, d in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs) == len(events)
    assert seqs[0] == 1


async def test_heartbeat_and_slow_subscriber() -> None:
    """空闲时发送保活注释行；消费者太慢时被断开而不是拖慢发布方。"""
    from app.core.events import event_stream

    local = bus.__class__()
    queue = local.subscribe(1)
    chunks = []
    stream = event_stream(1, queue, heartbeat=0.01)
    chunks.append(await asyncio.wait_for(stream.__anext__(), 1))
    assert chunks == [": ping\n\n"]
    local.publish(1, "run_failed", error="x")
    chunks.append(await stream.__anext__())
    assert "run_failed" in chunks[-1]
    with pytest.raises(StopAsyncIteration):
        await stream.__anext__()

    # 消费者队列塞满后再发布，订阅被移除而不是阻塞发布方。
    small = local.subscribe(2)
    for _ in range(small.maxsize + 1):
        local.publish(2, "turn")
    assert 2 not in local._subscribers or small not in local._subscribers[2]
