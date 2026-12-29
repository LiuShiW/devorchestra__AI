"""工作区文件接口：ZIP 导入导出、文件读写、命令执行。"""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.projects import _get_owned
from app.core.db import get_session
from app.core.security import get_current_user
from app.models.user import User
from app.schemas.workspace import FileWrite, RunCommand
from app.services import workspace
from app.services.sandbox import CommandRejected, run_cmd

router = APIRouter()

ZipResponse = Response


@router.post("/projects/{project_id}/workspace/import", status_code=status.HTTP_201_CREATED)
async def import_workspace(
    project_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """上传 ZIP 作为项目初始代码库。"""
    project = await _get_owned(project_id, user, session)
    data = await file.read()
    try:
        count = workspace.import_zip(project.id, data)
    except workspace.WorkspaceError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"files": count}


@router.get("/projects/{project_id}/workspace/export")
async def export_workspace(
    project_id: int,
    subdir: str = "",
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """把整个工作区或指定子目录打包下载。"""
    project = await _get_owned(project_id, user, session)
    try:
        data = workspace.export_zip(project.id, subdir)
    except workspace.WorkspaceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    filename = f"workspace-{project.id}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/workspace/files")
async def list_files(
    project_id: int,
    path: str = "",
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[str] | dict[str, str]:
    """列出目录内容；带上 ``path`` 且指向文件时返回文件内容。"""
    await _get_owned(project_id, user, session)
    try:
        target = workspace.workspace_root(project_id) / path if path else workspace.workspace_root(project_id)
        if path and target.is_file():
            return {"path": path, "content": workspace.read_file(project_id, path)}
        listing = workspace.list_files(project_id, path)
    except workspace.WorkspaceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if listing.startswith("(") and listing.endswith(")"):
        return []
    return listing.splitlines()


@router.put("/projects/{project_id}/workspace/files")
async def write_file(
    project_id: int,
    body: FileWrite,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """写入文件，父目录不存在时自动创建。"""
    await _get_owned(project_id, user, session)
    try:
        workspace.write_file(project_id, body.path, body.content)
    except workspace.WorkspaceError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"path": body.path, "status": "written"}


@router.post("/projects/{project_id}/workspace/cmd")
async def run_command(
    project_id: int,
    body: RunCommand,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """在项目工作区内执行白名单命令。"""
    await _get_owned(project_id, user, session)
    try:
        result = await run_cmd(body.command, workspace.workspace_root(project_id))
    except CommandRejected as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"ok": result.ok, "output": result.output, "duration": result.duration}
