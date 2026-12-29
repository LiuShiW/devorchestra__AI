"""工作流、版本和运行的请求/响应模型。"""

from datetime import datetime

from pydantic import BaseModel, Field


class WorkflowDefinition(BaseModel):
    """工作流定义：节点列表和起始节点。节点结构见 app/graph/compiler.py。"""

    start: str
    nodes: list[dict] = Field(min_length=1, max_length=100)


class WorkflowBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)


class WorkflowCreate(WorkflowBase):
    """新建工作流，必须带一版初始定义。"""

    definition: WorkflowDefinition


class WorkflowUpdate(BaseModel):
    """更新基本信息。修改定义请走「保存新版本」接口。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)


class WorkflowVersionRead(BaseModel):
    """一版工作流定义。"""

    id: int
    workflow_id: int
    version: int
    definition: dict
    created_at: datetime

    model_config = {"from_attributes": True}


class WorkflowRead(WorkflowBase):
    """工作流详情，附带最新版本的编号。"""

    id: int
    user_id: int
    current_version: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RunCreate(BaseModel):
    """启动一次运行。"""

    project_id: int
    workflow_id: int
    # 可选：使用指定版本；不传用最新版本。
    version: int | None = None
    # 给第一个角色的输入，不传则用项目描述。
    input: str | None = Field(default=None, max_length=20000)
    # 为真时接口立即返回，运行在后台执行，进度通过 SSE 接口 /runs/{id}/events 获取。
    stream: bool = False


class RunResume(BaseModel):
    """人工介入后提交用户输入，继续运行。"""

    input: str = Field(min_length=1, max_length=20000)
    # 为真时接口立即返回，续跑在后台执行，进度通过 SSE 接口获取。
    stream: bool = False


class RunRead(BaseModel):
    """运行记录。"""

    id: int
    project_id: int
    workflow_id: int
    workflow_version_id: int
    version: int
    status: str
    # 对话记录：每个角色的发言和工具调用。
    turns: list[dict]
    # 人工介入时的提示语；非暂停状态为空。
    pending_prompt: str | None = None
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}
