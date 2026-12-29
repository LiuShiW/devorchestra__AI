"""工作流运行服务：加载定义和角色、编译状态图、执行并保存运行记录。"""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.events import bus
from app.core.llm import create_chat_model
from app.graph.checkpoint_store import build_checkpointer
from app.graph.compiler import WorkflowDefinitionError, compile_workflow, initial_state
from app.rag.retrieval import build_context
from app.models.project import Project
from app.models.role import Role
from app.models.run import Run, RunEvent
from app.models.workflow import Workflow, WorkflowVersion

logger = logging.getLogger(__name__)

background_session_factory: Callable[[], async_sessionmaker[AsyncSession]] = get_session_factory
"""后台运行获取会话工厂的入口；测试用它指向测试数据库。"""

_background_tasks: set[asyncio.Task] = set()
"""正在后台执行的运行；持有引用，避免任务被垃圾回收。"""


async def load_roles(session: AsyncSession, user_id: int, definition: dict) -> dict[int, Role]:
    """取出定义中用到的全部角色，并校验它们都属于当前用户。"""
    role_ids = [n["role_id"] for n in definition["nodes"] if n.get("type") == "role"]
    # 并行分支里引用的角色也要一起取出。
    for branch in [b for n in definition["nodes"] if n.get("type") == "parallel" for b in n.get("branches", [])]:
        for node in (n for n in definition["nodes"] if n["id"] in branch):
            if node.get("role_id") is not None:
                role_ids.append(node["role_id"])
    if not role_ids:
        return {}
    rows = await session.scalars(select(Role).where(Role.id.in_(set(role_ids)), Role.user_id == user_id))
    roles = {r.id: r for r in rows}
    missing = set(role_ids) - set(roles)
    if missing:
        raise WorkflowDefinitionError(f"角色不存在或无权使用：{', '.join(map(str, missing))}")
    return roles


async def create_run_record(session: AsyncSession, project: Project, user_id: int, workflow_id: int, version: int | None) -> tuple[Run, WorkflowVersion]:
    """新建一条运行记录并落库，返回记录和它要使用的版本；此时还没有开始执行。"""
    workflow = await session.get(Workflow, workflow_id)
    if workflow is None or workflow.user_id != user_id:
        raise LookupError("Workflow not found")
    stmt = select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id)
    if version is not None:
        stmt = stmt.where(WorkflowVersion.version == version)
    wf_version = await session.scalar(stmt.order_by(WorkflowVersion.version.desc()).limit(1))
    if wf_version is None:
        raise LookupError("Workflow version not found")

    run = Run(project_id=project.id, workflow_id=workflow_id, workflow_version_id=wf_version.id, thread_id="")
    session.add(run)
    await session.flush()
    run.thread_id = f"run-{run.id}"
    await session.commit()
    return run, wf_version


async def start_run(session: AsyncSession, project: Project, user_id: int, workflow_id: int, version: int | None, text: str | None) -> Run:
    """启动一次运行并等待它结束（或暂停等待人工输入），返回更新后的运行记录。"""
    run, wf_version = await create_run_record(session, project, user_id, workflow_id, version)
    await _execute(session, run, wf_version, project, user_id, text, resume=False)
    return run


async def resume_run(session: AsyncSession, run: Run, user_id: int, text: str) -> Run:
    """人工介入后继续运行：用同一 thread_id 从检查点恢复。"""
    wf_version = await session.get(WorkflowVersion, run.workflow_version_id)
    project = await session.get(Project, run.project_id)
    await _execute(session, run, wf_version, project, user_id, text, resume=True)
    return run


async def start_run_in_background(run: Run, user_id: int, text: str | None) -> None:
    """在后台执行一次运行：调用方立即返回，进度通过 SSE 接口观看。"""
    _spawn(run.id, user_id, text, resume=False)


async def resume_run_in_background(run: Run, user_id: int, text: str) -> None:
    """在后台续跑一次暂停中的运行。"""
    run.status = "running"
    _spawn(run.id, user_id, text, resume=True)


def _spawn(run_id: int, user_id: int, text: str | None, resume: bool) -> None:
    task = asyncio.create_task(_run_in_background(run_id, user_id, text, resume))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def _run_in_background(run_id: int, user_id: int, text: str | None, resume: bool) -> None:
    """后台任务的主体：自己开会话执行运行；失败时记录日志并通过事件告知客户端。"""
    try:
        async with background_session_factory()() as session:
            run = await session.get(Run, run_id)
            wf_version = await session.get(WorkflowVersion, run.workflow_version_id)
            project = await session.get(Project, run.project_id)
            await _execute(session, run, wf_version, project, user_id, text, resume)
    except Exception:
        # 运行失败的状态已经写库并推送给客户端，这里只记日志，不让后台任务无声结束。
        logger.exception("后台运行 %s 失败", run_id)


async def _execute(session, run: Run, wf_version: WorkflowVersion, project: Project, user_id: int, text: str | None, resume: bool) -> None:
    """编译状态图并执行；resume 为真时把用户输入交回中断点。

    先落盘再发事件：每一步状态变化都先提交到数据库，再推送给订阅者。
    """
    pending: set[asyncio.Task] = set()

    def emit(event_type: str, **data) -> None:
        # 先写库再推送：写入放在单独的会话里异步进行，不阻塞运行，结束时统一等待完成。
        event = bus.publish(run.id, event_type, **data)
        task = asyncio.create_task(_persist_event(run.id, event))
        pending.add(task)
        task.add_done_callback(pending.discard)

    try:
        await _execute_inner(session, run, wf_version, project, user_id, text, resume, emit)
    except Exception as exc:
        try:
            run.status = "failed"
            run.finished_at = datetime.now(timezone.utc)
            run.result = {"turns": (run.result or {}).get("turns", []), "error": str(exc)}
            await session.commit()
            emit("run_failed", error=str(exc))
        finally:
            await _flush_events(pending)
        raise
    interrupted = (run.result or {}).get("pending_prompt")
    if run.status == "interrupted":
        emit("run_interrupted", prompt=interrupted)
    else:
        emit("run_finished", status=run.status)
    await _flush_events(pending)


async def _project_memory(session: AsyncSession, project: Project) -> dict[str, str]:
    """本项目以前运行留下的对话记录，每次运行一份，作为检索的来源。"""
    runs = await session.scalars(
        select(Run).where(Run.project_id == project.id, Run.status == "completed").order_by(Run.id)
    )
    memory = {}
    for previous in runs:
        turns = (previous.result or {}).get("turns") or []
        text = "\n".join(f"{turn.get('role')}：{turn.get('content', '')}" for turn in turns if turn.get("role") != "user")
        if text.strip():
            memory[f"run-{previous.id}"] = text
    return memory


async def _persist_event(run_id: int, event) -> None:
    """把一条事件写入数据库；写入失败只记日志，不影响运行本身。"""
    try:
        async with background_session_factory()() as session:
            session.add(RunEvent(run_id=run_id, seq=event.seq, type=event.type, data=dict(event.data)))
            await session.commit()
    except Exception:
        logger.exception("事件写入失败：run_id=%s seq=%s", run_id, event.seq)


async def _flush_events(pending: set[asyncio.Task]) -> None:
    """等待尚未完成的事件写入。"""
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def _execute_inner(session, run: Run, wf_version: WorkflowVersion, project: Project, user_id: int, text: str | None, resume: bool, emit) -> None:
    from langgraph.types import Command

    definition = wf_version.definition
    roles = await load_roles(session, user_id, definition)
    data_dir = Path(get_settings().DATA_DIR)
    workspace = data_dir / "projects" / str(user_id) / str(project.id)
    workspace.mkdir(parents=True, exist_ok=True)
    variables = {
        # 需求存放在项目描述里；内置角色提示词通过 {{project.requirement}} 引用，所以两个名字都提供。
        "project": {"name": project.name, "description": project.description, "requirement": project.description},
    }
    # 角色执行前先检索：从本项目以前各次运行的记录里找出与本次输入最相关的内容放进 {{context.rag}}。
    retrieval = build_context(
        user_id,
        project.id,
        await _project_memory(session, project),
        text or project.description or "",
    )
    variables["context"] = {"rag": retrieval["text"]}
    graph = compile_workflow(
        definition,
        roles,
        lambda role: create_chat_model(role.model, role.temperature),
        workspace,
        variables,
        checkpointer=build_checkpointer(),
        emit=emit,
    )
    config = {"configurable": {"thread_id": run.thread_id}, "recursion_limit": 200}
    run.status = "running"
    await session.commit()
    # 服务重启后内存里没有这次运行的事件，编号要接着数据库里最后一条往下排。
    last_seq = await session.scalar(select(func.max(RunEvent.seq)).where(RunEvent.run_id == run.id))
    if last_seq and not bus.buffered_seqs(run.id):
        bus.set_next_seq(run.id, last_seq + 1)
    emit("run_started", workflow_id=run.workflow_id, project_id=run.project_id, resumed=resume)
    emit("retrieval", hits=retrieval["hits"], degraded=retrieval["degraded"])
    if resume:
        result = await graph.ainvoke(Command(resume=text), config)
    else:
        result = await graph.ainvoke(initial_state(text or project.description or "请开始。"), config)
    interrupted = result.get("__interrupt__")
    if interrupted:
        run.status = "interrupted"
    else:
        run.status = result.get("status") or "completed"
        # 最后一节点没有后续连线时状态仍是 running，视为正常完成。
        if run.status == "running":
            run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
    run.result = {
        "turns": result.get("turns", []),
        "pending_prompt": interrupted[0].value.get("prompt") if interrupted else None,
    }
    await session.commit()
