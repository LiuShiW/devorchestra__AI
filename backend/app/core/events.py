"""运行事件总线：把工作流运行过程中的进度推给正在观看的客户端。

进程内的实现：每次运行保留一份有序事件记录，客户端随时连上来都能先收到已有事件，
断线后带上 Last-Event-ID 还能从断点续传。运行本身不依赖有没有人在看。
"""

import asyncio
import json
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

MAX_BUFFERED_EVENTS = 1000
"""单次运行最多保留的事件数，超出后丢弃最早的。"""

MAX_BUFFERED_RUNS = 200
"""最多保留多少次运行的事件记录，超出后淘汰最久没有更新的。"""

SUBSCRIBER_QUEUE_SIZE = 200
"""每个订阅者的事件队列长度；积压超过上限说明客户端太慢，会被断开。"""

TERMINAL_EVENTS = frozenset({"run_finished", "run_failed"})
"""事件流遇到这些事件后结束；``run_interrupted`` 不算结束，因为续跑后还有后续事件。"""


@dataclass
class RunEvent:
    """一条运行事件。``seq`` 在同一次运行内递增，用作 SSE 的事件 ID。"""

    seq: int
    type: str
    data: dict = field(default_factory=dict)

    def to_sse(self, run_id: int) -> str:
        """转成 SSE 文本帧：事件类型、ID 和 JSON 数据各占一行。"""
        payload = {"run_id": run_id, "type": self.type, "seq": self.seq, **self.data}
        # ensure_ascii=False 让中文原样传输；json.dumps 的输出是单行，符合 SSE 的行格式。
        body = json.dumps(payload, ensure_ascii=False)
        return f"id: {self.seq}\nevent: {self.type}\ndata: {body}\n\n"


class RunEventBus:
    """按运行 ID 保存事件并分发给订阅者。"""

    def __init__(self) -> None:
        self._buffers: OrderedDict[int, list[RunEvent]] = OrderedDict()
        self._subscribers: dict[int, set[asyncio.Queue[RunEvent | None]]] = {}
        self._next_seq: dict[int, int] = {}

    def publish(self, run_id: int, event_type: str, **data) -> RunEvent:
        """记录一条事件并分发给所有订阅者，返回这条事件。"""
        buffer = self._buffers.setdefault(run_id, [])
        event = RunEvent(seq=self._next_seq.get(run_id, 1), type=event_type, data=data)
        self._next_seq[run_id] = event.seq + 1
        buffer.append(event)
        if len(buffer) > MAX_BUFFERED_EVENTS:
            del buffer[: len(buffer) - MAX_BUFFERED_EVENTS]
        self._buffers.move_to_end(run_id)
        self._evict_old_runs()
        for queue in list(self._subscribers.get(run_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # 客户端消费太慢，断开它，不能拖慢运行。
                self.unsubscribe(run_id, queue)
        return event

    def set_next_seq(self, run_id: int, next_seq: int) -> None:
        """设置下一次事件的编号；服务重启后接着数据库里最后的编号往下排，避免重复。"""
        self._next_seq[run_id] = max(next_seq, self._next_seq.get(run_id, 1))

    def buffered_seqs(self, run_id: int) -> set[int]:
        """内存里还保留着的事件编号。"""
        return {event.seq for event in self._buffers.get(run_id, [])}

    def subscribe(self, run_id: int, after: int = 0, prefill: list[RunEvent] | None = None) -> asyncio.Queue[RunEvent | None]:
        """订阅某次运行：先补发 ``prefill`` 和编号大于 ``after`` 的历史事件，再实时接收新事件。"""
        queue: asyncio.Queue[RunEvent | None] = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_SIZE)
        self._subscribers.setdefault(run_id, set()).add(queue)
        for event in prefill or []:
            queue.put_nowait(event)
        for event in self._buffers.get(run_id, []):
            if event.seq > after:
                queue.put_nowait(event)
        return queue

    def unsubscribe(self, run_id: int, queue: asyncio.Queue[RunEvent | None]) -> None:
        """取消订阅；队列里放一个结束标记，让正在等待的消费者退出。"""
        subscribers = self._subscribers.get(run_id)
        if subscribers is not None:
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(run_id, None)
        try:
            queue.put_nowait(None)
        except asyncio.QueueFull:
            pass

    def has_event(self, run_id: int, event_type: str) -> bool:
        """这次运行是否已经产生过某种事件。"""
        return any(event.type == event_type for event in self._buffers.get(run_id, []))

    def clear(self) -> None:
        """清空全部事件记录并断开所有订阅者。"""
        for run_id, subscribers in list(self._subscribers.items()):
            for queue in list(subscribers):
                self.unsubscribe(run_id, queue)
        self._buffers.clear()
        self._next_seq.clear()

    def _evict_old_runs(self) -> None:
        """运行记录太多时，淘汰最久没有更新且当前无人订阅的那一次。"""
        while len(self._buffers) > MAX_BUFFERED_RUNS:
            oldest = next(iter(self._buffers))
            if self._subscribers.get(oldest):
                break
            self._buffers.pop(oldest)


bus = RunEventBus()
"""进程内唯一的事件总线。"""


async def event_stream(run_id: int, queue: asyncio.Queue[RunEvent | None], heartbeat: float = 15.0) -> AsyncIterator[str]:
    """把订阅队列转成 SSE 文本流；空闲时定期发注释行保活。"""
    while True:
        try:
            event = await asyncio.wait_for(queue.get(), timeout=heartbeat)
        except asyncio.TimeoutError:
            yield ": ping\n\n"
            continue
        if event is None:
            return
        yield event.to_sse(run_id)
        if event.type in TERMINAL_EVENTS:
            return
