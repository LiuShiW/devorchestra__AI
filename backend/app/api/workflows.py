"""工作流接口：增删改查、保存新版本，以及运行和续跑。"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.llm import is_llm_configured
from app.core.security import get_current_user
from app.graph.compiler import WorkflowDefinitionError
from app.models.project import Project
from app.models.role import Role
from app.models.run import Run
from app.models.user import User
from app.models.workflow import Workflow, WorkflowVersion
from app.schemas.workflow import (
    RunCreate,
    RunRead,
    RunResume,
    WorkflowCreate,
    WorkflowRead,
    WorkflowUpdate,
    WorkflowVersionRead,
)
from app.services import workflow_service

router = APIRouter()


async def _get_owned(workflow_id: int, user: User, session: AsyncSession) -> Workflow:
    """按 ID 取工作流并校验归属。"""
    workflow = await session.get(Workflow, workflow_id)
    if workflow is None or workflow.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    return workflow


async def _validate_definition(definition: dict, user: User, session: AsyncSession) -> None:
    """保存前校验定义：结构合法且引用的角色都属于当前用户。"""
    try:
        roles = await workflow_service.load_roles(session, user.id, definition)
        from app.graph.compiler import _validate

        _validate(definition, roles)
    except (WorkflowDefinitionError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def _run_read(run: Run, version: int) -> RunRead:
    """把运行记录转成响应。"""
    result = run.result or {}
    return RunRead(
        id=run.id,
        project_id=run.project_id,
        workflow_id=run.workflow_id,
        version=version,
        workflow_version_id=run.workflow_version_id,
        status=run.status,
        turns=result.get("turns", []),
        pending_prompt=result.get("pending_prompt"),
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


@router.get("", response_model=list[WorkflowRead])
async def list_workflows(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """列出当前用户的工作流。"""
    rows = await session.scalars(select(Workflow).where(Workflow.user_id == user.id).order_by(Workflow.id.desc()))
    return [WorkflowRead.model_validate(w) for w in rows]


@router.post("", response_model=WorkflowRead, status_code=status.HTTP_201_CREATED)
async def create_workflow(
    body: WorkflowCreate, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    """新建工作流并保存第 1 版定义。"""
    await _validate_definition(body.definition.model_dump(), user, session)
    workflow = Workflow(user_id=user.id, name=body.name, description=body.description)
    session.add(workflow)
    await session.flush()
    session.add(WorkflowVersion(workflow_id=workflow.id, version=1, definition=body.definition.model_dump()))
    workflow.current_version = 1
    await session.commit()
    await session.refresh(workflow)
    return WorkflowRead.model_validate(workflow)


@router.post("/runs", response_model=RunRead, status_code=status.HTTP_201_CREATED)
async def create_run(body: RunCreate, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """启动一次运行。``stream`` 为假时等待运行结束（或暂停）再返回；为真时立即返回，进度走 SSE。"""
    if not is_llm_configured():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="尚未配置大模型密钥（LLM_API_KEY）")
    project = await _get_project(body.project_id, user, session)
    try:
        if body.stream:
            run, _ = await workflow_service.create_run_record(session, project, user.id, body.workflow_id, body.version)
            await workflow_service.start_run_in_background(run, user.id, body.input)
        else:
            run = await workflow_service.start_run(session, project, user.id, body.workflow_id, body.version, body.input)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowDefinitionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return _run_read(run, await _version_of(run, session))


@router.get("/runs", response_model=list[RunRead])
async def list_runs(project_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """列出某个项目下的运行记录。"""
    await _get_project(project_id, user, session)
    rows = await session.scalars(select(Run).where(Run.project_id == project_id).order_by(Run.id.desc()))
    return [_run_read(r, await _version_of(r, session)) for r in rows]


async def _version_of(run: Run, session: AsyncSession) -> int:
    """取运行所用的工作流版本号。"""
    v = await session.get(WorkflowVersion, run.workflow_version_id)
    return v.version if v else 0


@router.get("/runs/{run_id}", response_model=RunRead)
async def get_run(run_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """取一次运行的详情。"""
    run = await _get_run(run_id, user, session)
    return _run_read(run, await _version_of(run, session))


@router.post("/runs/{run_id}/resume", response_model=RunRead)
async def resume_run(run_id: int, body: RunResume, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """人工介入后提交输入并继续运行。"""
    run = await _get_run(run_id, user, session)
    if run.status != "interrupted":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该运行不在等待人工输入状态")
    if body.stream:
        await workflow_service.resume_run_in_background(run, user.id, body.input)
    else:
        await workflow_service.resume_run(session, run, user.id, body.input)
    return _run_read(run, await _version_of(run, session))


@router.get("/{workflow_id}", response_model=WorkflowRead)
async def get_workflow(workflow_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """取工作流详情。"""
    return WorkflowRead.model_validate(await _get_owned(workflow_id, user, session))


@router.patch("/{workflow_id}", response_model=WorkflowRead)
async def update_workflow(
    workflow_id: int, body: WorkflowUpdate, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    """更新名称和描述。"""
    workflow = await _get_owned(workflow_id, user, session)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(workflow, field, value)
    await session.commit()
    await session.refresh(workflow)
    return WorkflowRead.model_validate(workflow)


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(workflow_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """删除工作流及其全部版本。"""
    workflow = await _get_owned(workflow_id, user, session)
    # 先删历史版本，避免外键约束阻止删除。
    for version in await session.scalars(select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id)):
        await session.delete(version)
    # 先把版本删除落库，保证删除顺序早于工作流本身。
    await session.flush()
    await session.delete(workflow)
    await session.commit()


@router.get("/{workflow_id}/versions", response_model=list[WorkflowVersionRead])
async def list_versions(workflow_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """列出工作流的历史版本，新版本在前。"""
    await _get_owned(workflow_id, user, session)
    rows = await session.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id).order_by(WorkflowVersion.version.desc())
    )
    return [WorkflowVersionRead.model_validate(v) for v in rows]


@router.post("/{workflow_id}/versions", response_model=WorkflowVersionRead, status_code=status.HTTP_201_CREATED)
async def save_version(
    workflow_id: int,
    body: WorkflowCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """保存一版新的定义；旧版本保留，历史运行不受影响。"""
    workflow = await _get_owned(workflow_id, user, session)
    await _validate_definition(body.definition.model_dump(), user, session)
    workflow.current_version += 1
    version = WorkflowVersion(workflow_id=workflow.id, version=workflow.current_version, definition=body.definition.model_dump())
    session.add(version)
    await session.commit()
    await session.refresh(version)
    return WorkflowVersionRead.model_validate(version)


@router.get("/{workflow_id}/versions/{version}", response_model=WorkflowVersionRead)
async def get_version(workflow_id: int, version: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """取指定版本的定义。"""
    await _get_owned(workflow_id, user, session)
    row = await session.scalar(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id, WorkflowVersion.version == version)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")
    return WorkflowVersionRead.model_validate(row)


async def _get_run(run_id: int, user: User, session: AsyncSession) -> Run:
    """取运行记录并校验归属（通过项目归属）。"""
    run = await session.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    project = await session.get(Project, run.project_id)
    if project is None or project.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return run


async def _get_project(project_id: int, user: User, session: AsyncSession) -> Project:
    """取项目并校验归属。"""
    project = await session.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project

