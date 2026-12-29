"""项目接口：项目的增删改查，所有操作只作用于当前用户自己的项目。"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.security import get_current_user
from app.models.project import Project
from app.models.user import User
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate

router = APIRouter()


async def _get_owned(project_id: int, user: User, session: AsyncSession) -> Project:
    """按 ID 取项目并校验归属；不是自己的项目一律按「不存在」处理（404），不泄露他人数据。"""
    project = await session.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.get("", response_model=list[ProjectRead])
async def list_projects(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """按创建时间倒序列出当前用户的项目。"""
    rows = await session.scalars(
        select(Project).where(Project.user_id == user.id).order_by(Project.id.desc())
    )
    return [ProjectRead.model_validate(p) for p in rows]


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ProjectRead:
    """新建项目，状态默认为 active。"""
    project = Project(user_id=user.id, name=body.name, description=body.description)
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return ProjectRead.model_validate(project)


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(
    project_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ProjectRead:
    """取单个项目详情。"""
    return ProjectRead.model_validate(await _get_owned(project_id, user, session))


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: int,
    body: ProjectUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ProjectRead:
    """更新项目：只修改请求中出现的字段（exclude_unset）。"""
    project = await _get_owned(project_id, user, session)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    await session.commit()
    await session.refresh(project)
    return ProjectRead.model_validate(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> None:
    """删除项目。"""
    project = await _get_owned(project_id, user, session)
    await session.delete(project)
    await session.commit()
