"""工作区接口的请求与响应模型。"""

from pydantic import BaseModel, Field


class FileWrite(BaseModel):
    """写入文件。"""

    path: str = Field(min_length=1, description="相对工作区的文件路径")
    content: str = ""


class RunCommand(BaseModel):
    """执行命令。"""

    command: str = Field(min_length=1, max_length=2000)
