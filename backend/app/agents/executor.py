"""通用角色执行器：把角色定义变成一个可运行的 Agent。

每个角色 = 系统提示词（渲染后的模板）+ 绑定到工作区的工具 + 指定模型。
试运行时单独运行这个 Agent 并记录每一步工具调用；
工作流运行时同一个执行器作为图中的角色节点。
"""

from dataclasses import dataclass, field
from collections.abc import Callable
from pathlib import Path

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain.agents import create_agent

from app.agents.prompt import render
from app.agents.tools import bind_tools, truncate
from app.models.role import Role

DEFAULT_MAX_STEPS = 8
"""单次试运行允许的最大工具调用轮数，防止模型陷入循环。"""


@dataclass
class Step:
    """一次工具调用及其结果。"""

    tool: str
    input: str
    output: str


@dataclass
class RunResult:
    """角色执行结果。"""

    content: str
    steps: list[Step] = field(default_factory=list)
    stopped_by: str | None = None
    tokens_used: int | None = None


class RoleExecutor:
    """按角色定义构造并运行一个 ReAct Agent。"""

    def __init__(self, role: Role, workspace: Path | None, variables: dict | None = None):
        self.role = role
        self.workspace = workspace
        self.variables = variables or {}

    def system_prompt(self) -> tuple[str, list[str]]:
        """渲染角色的系统提示词，返回 (提示词, 缺失变量列表)。"""
        return render(self.role.prompt, self.variables)

    def tools(self):
        """把角色声明的工具绑定到工作区。没有工作区时无法使用工具。"""
        if not self.role.tools:
            return []
        if self.workspace is None:
            raise ValueError("该角色使用了工具，但没有可用的工作区")
        return bind_tools(self.role.tools, self.workspace)

    async def run(
        self,
        text: str,
        model: BaseChatModel,
        max_steps: int = DEFAULT_MAX_STEPS,
        on_event: Callable[[str, dict], None] | None = None,
    ) -> RunResult:
        """运行角色并把输入交给它，返回最终回复和工具调用记录。

        ``on_event(事件类型, 数据)`` 可选：每发生一次工具调用或拿到结果时回调，用于实时推送进度。
        """
        system_prompt, _ = self.system_prompt()
        # create_agent 是官方推荐的 ReAct Agent 入口，取代已废弃的 langgraph.prebuilt.create_react_agent。
        agent = create_agent(model, self.tools(), system_prompt=system_prompt)
        # 每轮包含一次模型调用和一次工具执行，因此递归上限约为轮数的两倍。
        config = {"recursion_limit": max_steps * 2 + 2}
        steps: list[Step] = []
        pending: dict[str, str] = {}  # 工具调用 ID -> 工具名
        final = ""
        tokens = 0

        stream = agent.astream({"messages": [HumanMessage(content=text)]}, config, stream_mode="updates")
        async for update in stream:
            for node_output in update.values():
                if not isinstance(node_output, dict):
                    continue
                for message in node_output.get("messages", []):
                    if isinstance(message, AIMessage):
                        final = message.content if isinstance(message.content, str) else str(message.content)
                        usage = message.usage_metadata or {}
                        tokens += usage.get("total_tokens", 0)
                        for call in message.tool_calls:
                            pending[call["id"]] = call["name"]
                            steps.append(Step(call["name"], str(call["args"]), ""))
                            if on_event:
                                on_event("tool_call", {"tool": call["name"], "input": str(call["args"])})
                    elif isinstance(message, ToolMessage):
                        name = pending.get(message.tool_call_id, message.name or "")
                        output = message.content if isinstance(message.content, str) else str(message.content)
                        # 补全对应步骤的输出；找不到对应步骤时追加一条。
                        for step in reversed(steps):
                            if step.tool == name and not step.output:
                                step.output = truncate(output)
                                break
                        else:
                            steps.append(Step(name, "", truncate(output)))
                        if on_event:
                            on_event("tool_result", {"tool": name, "output": truncate(output)})

        stopped_by = next((w for w in self.role.stop_words if w and w in final), None)
        return RunResult(final, steps, stopped_by, tokens or None)
