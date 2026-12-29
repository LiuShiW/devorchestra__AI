"""角色接口：角色的增删改查、内置模板列表和单角色试运行。"""

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.executor import RoleExecutor
from app.agents.templates import ROLE_TEMPLATES
from app.agents.tools import TOOL_CATALOG
from app.core.config import get_settings
from app.core.db import get_session
from app.core.llm import create_chat_model, is_llm_configured
from app.core.security import get_current_user
from app.models.project import Project
from app.models.role import Role
from app.models.user import User
from app.schemas.role import (
    RoleCreate,
    RoleRead,
    RoleUpdate,
    TryRunPreview,
    TryRunRequest,
    TryRunResult,
)

router = APIRouter()


async def _get_owned(role_id: int, user: User, session: AsyncSession) -> Role:
    """按 ID 取角色并校验归属；不是自己的角色按「不存在」处理（404）。"""
    role = await session.get(Role, role_id)
    if role is None or role.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    return role


async def _get_model_for_role(role: Role):
    """为角色创建模型实例。写成独立函数是为了在测试中可以被替换成假模型。"""
    return create_chat_model(role.model, role.temperature)


def _workspace_for(user: User, role: Role, project: Project | None) -> Path:
    """确定角色文件工具的工作区：有项目用项目目录，没有则用该角色的草稿目录。"""
    data_dir = Path(get_settings().DATA_DIR)
    if project is not None:
        return data_dir / "projects" / str(user.id) / str(project.id)
    return data_dir / "try_runs" / str(user.id) / str(role.id)


@router.get("/templates", response_model=list[RoleRead])
async def list_templates(user: User = Depends(get_current_user)) -> list[RoleRead]:
    """列出内置角色模板。返回结构与普通角色一致，便于前端复用展示组件。"""
    now = datetime.now()
    # 模板没有真实 ID，用负数区分，避免与已保存的角色混淆。
    return [
        RoleRead(
            id=-(index + 1),
            user_id=user.id,
            is_builtin=True,
            created_at=now,
            updated_at=now,
            **role.model_dump(),
        )
        for index, role in enumerate(ROLE_TEMPLATES)
    ]


@router.get("/tools")
async def list_tools(user: User = Depends(get_current_user)) -> dict[str, str]:
    """列出可绑定到角色的工具及其说明。"""
    return TOOL_CATALOG


@router.get("", response_model=list[RoleRead])
async def list_roles(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """列出当前用户的全量角色，按创建时间正序。"""
    rows = await session.scalars(
        select(Role).where(Role.user_id == user.id).order_by(Role.id.asc())
    )
    return [RoleRead.model_validate(r) for r in rows]


@router.post("", response_model=RoleRead, status_code=status.HTTP_201_CREATED)
async def create_role(
    body: RoleCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RoleRead:
    """新建角色。同一用户下角色名重复返回 409；绑定了不存在的工具返回 400。"""
    unknown = [t for t in body.tools if t not in TOOL_CATALOG]
    if unknown:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"未知工具：{', '.join(unknown)}")
    role = Role(user_id=user.id, **body.model_dump())
    session.add(role)
    try:
        await session.commit()
    except IntegrityError as exc:
        # 唯一约束被触发说明同名角色已存在。
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="同名角色已存在") from exc
    await session.refresh(role)
    return RoleRead.model_validate(role)


@router.get("/{role_id}", response_model=RoleRead)
async def get_role(
    role_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RoleRead:
    """取单个角色详情。"""
    return RoleRead.model_validate(await _get_owned(role_id, user, session))


@router.patch("/{role_id}", response_model=RoleRead)
async def update_role(
    role_id: int,
    body: RoleUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RoleRead:
    """更新角色：只修改请求中出现的字段。"""
    role = await _get_owned(role_id, user, session)
    if body.tools is not None:
        unknown = [t for t in body.tools if t not in TOOL_CATALOG]
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=f"未知工具：{', '.join(unknown)}"
            )
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(role, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        # 改名时撞上已有角色名。
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="同名角色已存在") from exc
    await session.refresh(role)
    return RoleRead.model_validate(role)


@router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(
    role_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> None:
    """删除角色。"""
    role = await _get_owned(role_id, user, session)
    await session.delete(role)
    await session.commit()


@router.post("/{role_id}/try-run", response_model=TryRunResult | TryRunPreview)
async def try_run_role(
    role_id: int,
    body: TryRunRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TryRunResult | TryRunPreview:
    """试运行：用一段输入测试单个角色。

    预览模式只返回渲染后的提示词和工具列表，不调用模型；
    正常模式会真实调用模型并记录每一步工具调用。
    """
    role = await _get_owned(role_id, user, session)
    project = None
    if body.project_id is not None:
        # 关联项目必须是自己的，否则按不存在处理。
        project = await session.get(Project, body.project_id)
        if project is None or project.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    # 变量优先级：请求自带的 variables > project.* > context.*
    variables: dict = {"context": {"rag": ""}}
    if project is not None:
        variables["project"] = {"name": project.name, "description": project.description, "requirement": project.description}
    variables.update(body.variables)

    workspace = _workspace_for(user, role, project)
    try:
        executor = RoleExecutor(role, workspace, variables)
        tools = executor.tools()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    system_prompt, missing = executor.system_prompt()
    if body.preview:
        return TryRunPreview(system_prompt=system_prompt, tools=[t.name for t in tools], missing_variables=missing)
    if not is_llm_configured():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="尚未配置大模型密钥（LLM_API_KEY）")

    # 工具需要写文件时才创建工作区目录。
    workspace.mkdir(parents=True, exist_ok=True)
    model = await _get_model_for_role(role)
    result = await executor.run(body.input, model)
    return TryRunResult(
        content=result.content,
        steps=[{"tool": s.tool, "input": s.input, "output": s.output} for s in result.steps],
        stopped_by=result.stopped_by,
        tokens_used=result.tokens_used,
    )
