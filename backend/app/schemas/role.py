"""角色的请求/响应模型。"""

from datetime import datetime

from pydantic import BaseModel, Field

ROLE_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_-]{0,49}$"
"""角色名规则：以字母开头，只允许字母、数字、下划线和连字符。

角色名会作为 Agent 名称传给模型接口，必须是 ASCII；中文名放在 display_name。
"""

TOOL_NAME_PATTERN = r"^[a-z][a-z0-9_]*$"


class RoleBase(BaseModel):
    name: str = Field(pattern=ROLE_NAME_PATTERN)
    display_name: str = Field(min_length=1, max_length=100)
    # 提示词支持 {{project.requirement}}、{{context.rag}} 等变量，运行时替换。
    prompt: str = Field(default="", max_length=20000)
    description: str = Field(default="", max_length=500)
    # 为空表示使用系统默认模型。
    model: str = Field(default="", max_length=100)
    temperature: float = Field(default=0.3, ge=0, le=2)
    tools: list[str] = Field(default_factory=list, max_length=50)
    # 可以交接给的角色名，以及该角色的结束词。
    handoff_targets: list[str] = Field(default_factory=list, max_length=50)
    stop_words: list[str] = Field(default_factory=list, max_length=20)


class RoleCreate(RoleBase):
    """新建角色。"""


class RoleUpdate(BaseModel):
    """更新角色：字段全部可选，只更新传入的字段。"""

    name: str | None = Field(default=None, pattern=ROLE_NAME_PATTERN)
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    prompt: str | None = Field(default=None, max_length=20000)
    description: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=100)
    temperature: float | None = Field(default=None, ge=0, le=2)
    tools: list[str] | None = Field(default=None, max_length=50)
    handoff_targets: list[str] | None = Field(default=None, max_length=50)
    stop_words: list[str] | None = Field(default=None, max_length=20)


class RoleRead(RoleBase):
    """角色详情。"""

    id: int
    user_id: int
    is_builtin: bool
    created_at: datetime
    updated_at: datetime

    # 允许直接从 ORM 对象构造。
    model_config = {"from_attributes": True}


class TryRunRequest(BaseModel):
    """试运行请求：用一段输入测试单个角色。"""

    input: str = Field(min_length=1, max_length=20000)
    # 关联项目后，提示词可用 {{project.requirement}}，文件工具落在该项目工作区。
    project_id: int | None = None
    # 预览模式：只返回渲染后的提示词和绑定的工具，不调用模型。
    preview: bool = False
    # 额外的提示词变量（最高优先级）。
    variables: dict[str, str] = Field(default_factory=dict)


class ToolStep(BaseModel):
    """一次工具调用的记录。"""

    tool: str
    input: str
    output: str


class TryRunPreview(BaseModel):
    """预览结果。"""

    system_prompt: str
    tools: list[str]
    # 模板中出现但本次没有提供值的变量名。
    missing_variables: list[str]


class TryRunResult(BaseModel):
    """试运行结果。"""

    content: str
    steps: list[ToolStep]
    # 输出命中了哪个结束词；未命中为空。
    stopped_by: str | None
    tokens_used: int | None
