"""SSE 接口：把工作流运行的进度实时推给客户端。"""

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.workflows import _get_run
from app.core.config import get_settings
from app.core.db import get_session
from app.core.events import bus, event_stream
from app.core.security import get_current_user_flexible
from app.models.run import Run
from app.models.user import User

router = APIRouter()

FINISHED_STATUSES = {"completed", "loop_detected", "step_limit", "failed"}
"""不会再变化的运行状态。"""


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: int,
    user: User = Depends(get_current_user_flexible),
    session: AsyncSession = Depends(get_session),
    last_event_id: int | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    """实时推送一次运行的事件。

    浏览器的 EventSource 无法设置请求头，所以令牌也可以放在 ``?token=`` 里。
    断线重连时带 ``Last-Event-ID``，只补发这之后的事件。
    """
    run = await _get_run(run_id, user, session)
    queue = bus.subscribe(run_id, after=last_event_id or 0)
    await _announce_current_state(run)
    heartbeat = get_settings().SSE_HEARTBEAT_SECONDS
    return StreamingResponse(
        _until_client_disconnects(run_id, queue, heartbeat),
        media_type="text/event-stream",
        # 禁用代理和浏览器缓存，否则事件会被缓冲后才送达。
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _announce_current_state(run: Run) -> None:
    """进程重启后事件记录会丢失；按数据库里的运行状态补一条当前状态，避免客户端一直等待。"""
    if bus.has_event(run.id, "run_started"):
        return
    if run.status == "interrupted":
        prompt = (run.result or {}).get("pending_prompt")
        bus.publish(run.id, "run_interrupted", prompt=prompt)
    elif run.status in FINISHED_STATUSES:
        bus.publish(run.id, "run_finished", status=run.status)


async def _until_client_disconnects(run_id: int, queue, heartbeat: float):
    """客户端断开（或事件流结束）时取消订阅，避免订阅者越积越多。"""
    try:
        async for chunk in event_stream(run_id, queue, heartbeat):
            yield chunk
    finally:
        bus.unsubscribe(run_id, queue)
