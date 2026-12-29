"""工作流运行服务：加载定义和角色、编译状态图、执行并保存运行记录。"""

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.llm import create_chat_model
from app.graph.checkpoint_store import build_checkpointer
from app.graph.compiler import WorkflowDefinitionError, compile_workflow, initial_state
from app.models.project import Project
from app.models.role import Role
from app.models.run import Run
from app.models.workflow import Workflow, WorkflowVersion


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


async def start_run(session: AsyncSession, project: Project, user_id: int, workflow_id: int, version: int | None, text: str | None) -> Run:
    """启动一次运行：取版本、编译、执行，并把结果写回运行记录。"""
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
    await _execute(session, run, wf_version, project, user_id, text, resume=False)
    return run


async def resume_run(session: AsyncSession, run: Run, user_id: int, text: str) -> Run:
    """人工介入后继续运行：用同一 thread_id 从检查点恢复。"""
    wf_version = await session.get(WorkflowVersion, run.workflow_version_id)
    project = await session.get(Project, run.project_id)
    await _execute(session, run, wf_version, project, user_id, text, resume=True)
    return run


async def _execute(session, run: Run, wf_version: WorkflowVersion, project: Project, user_id: int, text: str | None, resume: bool) -> None:
    """编译状态图并执行；resume 为真时把用户输入交回中断点。"""
    from langgraph.types import Command

    definition = wf_version.definition
    roles = await load_roles(session, user_id, definition)
    data_dir = Path(get_settings().DATA_DIR)
    workspace = data_dir / "projects" / str(user_id) / str(project.id)
    workspace.mkdir(parents=True, exist_ok=True)
    variables = {
        "project": {"name": project.name, "description": project.description},
        "context": {"rag": ""},
    }
    graph = compile_workflow(
        definition,
        roles,
        lambda role: create_chat_model(role.model, role.temperature),
        workspace,
        variables,
        checkpointer=build_checkpointer(),
    )
    config = {"configurable": {"thread_id": run.thread_id}, "recursion_limit": 200}
    if resume:
        run.status = "running"
        result = await graph.ainvoke(Command(resume=text), config)
    else:
        run.status = "running"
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
