"""工作流编译：把工作流定义（节点 + 连线）编译成可运行的 LangGraph 状态图。

节点类型：
- role：执行一个角色（通用角色执行器），按连线或交接目标选择下一个节点；
- parallel：多条分支并行执行，全部完成后汇合到下一节点；
- human：人工介入，暂停运行等待用户输入后继续；
- condition：按上一个角色的输出选择分支，并带轮数上限；
- end：结束。

通用防循环：同一对相邻角色在最近 8 步里出现 3 次以上，或总步数超过上限，运行以 loop_detected 结束。
"""

import asyncio
import operator
from collections.abc import Awaitable, Callable
from typing import Annotated, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.executor import RoleExecutor
from app.models.role import Role

MAX_STEPS = 40
"""一次运行的总步数上限。"""

LOOP_WINDOW = 8
LOOP_THRESHOLD = 3
"""最近 LOOP_WINDOW 步内同一对相邻角色出现 LOOP_THRESHOLD 次即判定为循环。"""

DEFAULT_MAX_ROUNDS = 2
"""条件节点不设置 max_rounds 时的回退上限。"""

Emit = Callable[..., None]
"""进度回调：``emit(事件类型, **数据)``。运行过程中不访问数据库，只把发生的事情报出去。"""


def _noop_emit(*args, **kwargs) -> None:
    """没有订阅者时的空回调。"""


class WorkflowDefinitionError(ValueError):
    """工作流定义不合法。"""


def _merge_rounds(a: dict | None, b: dict | None) -> dict:
    """并行分支的轮数计数按分支相加。"""
    result = dict(a or {})
    for key, value in (b or {}).items():
        result[key] = result.get(key, 0) + value
    return result


class GraphState(TypedDict, total=False):
    """工作流运行中的共享状态。"""

    # 每个角色节点追加一条发言记录；reducer 用加法把各节点（含并行分支）的记录合并。
    turns: Annotated[list[dict], operator.add]
    # 最新一条角色输出，作为下一个角色的输入和条件节点的判断依据。
    output: str
    # 已执行的步数，每经过一个节点加 1。
    steps: Annotated[int, operator.add]
    status: str
    # 条件节点选中的下一个节点，供路由函数读取。
    branch: str
    # 条件节点各分支的进入次数，用于限制回退轮数。
    rounds: Annotated[dict[str, int], _merge_rounds]

NodeFunc = Callable[[GraphState], Awaitable[dict]]


class _Context:
    """编译期间共享的对象：角色定义、模型工厂、工作区和提示词变量。"""

    def __init__(self, roles: dict[int, Role], model_factory, workspace, variables: dict, emit: Emit | None = None):
        self.roles = roles
        self.model_factory = model_factory
        self.workspace = workspace
        self.variables = variables
        self.emit = emit or _noop_emit
        self.nodes: dict[str, dict] = {}
        self.next_of: dict[str, list[str]] = {}


def _detect_loop(turns: list[dict]) -> bool:
    """检查最近窗口内是否有同一对相邻角色反复出现。"""
    roles = [t["role"] for t in turns[-(LOOP_WINDOW + 1) :]]
    pairs = list(zip(roles, roles[1:]))
    if len(pairs) < LOOP_THRESHOLD:
        return False
    return pairs.count(pairs[-1]) >= LOOP_THRESHOLD


def _route_role(node_id: str, ctx: _Context) -> Callable[[GraphState], str]:
    """角色节点执行后的去向：命中结束词则结束，否则按输出中提到的交接目标选择。"""

    def route(state: GraphState) -> str:
        if state.get("status") in {"loop_detected", "step_limit"}:
            return END
        role = ctx.roles[ctx.nodes[node_id]["role_id"]]
        output = state.get("output", "")
        if any(w and w in output for w in role.stop_words):
            return END
        targets = ctx.next_of[node_id]
        if len(targets) > 1:
            # 多个去向时，优先选择名字出现在输出里的目标角色（交接）。
            for target in targets:
                target_role = ctx.roles.get(ctx.nodes[target].get("role_id"))
                if target_role and (target_role.name in output or target_role.display_name in output):
                    return target
        return targets[0] if targets else END

    return route


def _route_plain(node_id: str, ctx: _Context) -> Callable[[GraphState], str]:
    """没有分支的节点只有一个去向。"""

    def route(state: GraphState) -> str:
        if state.get("status") in {"loop_detected", "step_limit"}:
            return END
        targets = ctx.next_of[node_id]
        return targets[0] if targets else END

    return route


def _make_node(node_id: str, ctx: _Context) -> NodeFunc:
    """为定义中的一个节点生成图节点函数。"""
    node = ctx.nodes[node_id]
    kind = node["type"]

    if kind == "role":
        role = ctx.roles[node["role_id"]]
        targets = ctx.next_of[node_id]

        async def role_node(state: GraphState) -> dict:
            if state.get("status") in {"loop_detected", "step_limit"}:
                return {"steps": 1}
            ctx.emit("node_started", node=node_id, node_type="role", role=role.name, display_name=role.display_name)
            if state.get("steps", 0) + 1 > MAX_STEPS:
                return {"steps": 1, "status": "step_limit"}
            current = state.get("output", "")
            # 把当前角色接到已有记录后面，检查最近窗口内是否反复出现同一对交接。
            if _detect_loop(state.get("turns", []) + [{"role": role.name}]):
                ctx.emit("turn", role=role.name, display_name=role.display_name, content="检测到角色间循环，运行已停止。")
                return {
                    "turns": [{"role": role.name, "display_name": role.display_name, "content": "检测到角色间循环，运行已停止。"}],
                    "steps": 1,
                    "status": "loop_detected",
                }
            executor = RoleExecutor(role, ctx.workspace, ctx.variables)
            model = ctx.model_factory(role)
            result = await executor.run(
                current or "请开始。",
                model,
                on_event=lambda kind, data, _role=role: ctx.emit(kind, role=_role.name, **data),
            )
            turn = {"role": role.name, "display_name": role.display_name, "content": result.content}
            if result.steps:
                turn["tools"] = [
                    {"tool": s.tool, "input": s.input, "output": s.output} for s in result.steps
                ]
            ctx.emit("turn", role=role.name, display_name=role.display_name, content=result.content)
            return {"turns": [turn], "output": result.content, "steps": 1}

        return role_node

    if kind == "human":
        prompt = node.get("prompt", "请输入你的意见：")

        async def human_node(state: GraphState) -> dict:
            # interrupt 让图在这里暂停并写入检查点；用户提交后从检查点恢复，返回值即用户输入。
            user_input = interrupt({"prompt": prompt, "output": state.get("output", "")})
            text = str(user_input)
            ctx.emit("turn", role="user", display_name="用户", content=text)
            return {
                "turns": [{"role": "user", "display_name": "用户", "content": text}],
                "output": text,
                "steps": 1,
                "status": "running",
            }

        return human_node

    if kind == "condition":
        rules = node.get("rules", [])
        default_goto = node.get("default_goto")

        async def condition_node(state: GraphState) -> dict:
            output = state.get("output", "")
            goto = default_goto
            for rule in rules:
                if rule["contains"] in output:
                    goto = rule["goto"]
                    break
            rounds = dict(state.get("rounds", {}))
            rounds[goto] = rounds.get(goto, 0) + 1
            limit = node.get("max_rounds", DEFAULT_MAX_ROUNDS)
            if limit and rounds[goto] > limit and goto != default_goto:
                # 回退次数用尽：按默认分支继续，避免在返工循环里出不来。
                goto = default_goto
            ctx.emit("branch", node=node_id, goto=goto)
            return {"rounds": rounds, "branch": goto, "steps": 1}

        return condition_node

    if kind == "parallel":
        branches = node["branches"]

        async def parallel_node(state: GraphState) -> dict:
            # 每条分支编译成独立子图并行执行；分支里的角色节点共享同一份输入。
            ctx.emit("node_started", node=node_id, node_type="parallel", branches=len(branches))
            subgraphs = [compile_workflow(_sub_definition(branch, ctx), ctx.roles, ctx.model_factory, ctx.workspace, ctx.variables) for branch in branches]
            results = await asyncio.gather(*(g.ainvoke(dict(state)) for g in subgraphs))
            merged: dict = {"steps": 1}
            turns = []
            for r in results:
                turns.extend(r.get("turns", []))
                merged["output"] = r.get("output", merged.get("output", ""))
            merged["turns"] = turns
            return merged

        return parallel_node

    if kind == "end":

        async def end_node(state: GraphState) -> dict:
            return {"status": "completed", "steps": 1}

        return end_node

    raise WorkflowDefinitionError(f"节点 {node_id} 的类型未知：{kind}")


def _sub_definition(branch: list[str], ctx: _Context) -> dict:
    """把并行分支里的节点提取成一份子工作流定义。"""
    ids = set(branch)
    return {
        "start": branch[0],
        "nodes": [dict(ctx.nodes[n], next=[x for x in ctx.next_of[n] if x in ids]) for n in branch],
    }


def _validate(definition: dict, roles: dict[int, Role]) -> dict[str, dict]:
    """校验定义并建立索引，返回节点索引。"""
    if not isinstance(definition, dict) or not definition.get("nodes"):
        raise WorkflowDefinitionError("工作流至少需要一个节点")
    nodes = definition["nodes"]
    ids = [n.get("id") for n in nodes]
    if len(set(ids)) != len(ids) or not all(ids):
        raise WorkflowDefinitionError("节点 id 不能为空且不能重复")
    if definition.get("start") not in ids:
        raise WorkflowDefinitionError("起始节点不存在")
    for node in nodes:
        kind = node.get("type")
        if kind == "role" and node.get("role_id") not in roles:
            raise WorkflowDefinitionError(f"节点 {node['id']} 引用了不存在的角色")
        if kind not in {"role", "parallel", "human", "condition", "end"}:
            raise WorkflowDefinitionError(f"节点 {node['id']} 的类型未知：{kind}")
        if kind == "condition":
            gotos = [r["goto"] for r in node.get("rules", [])] + [node.get("default_goto")]
            if not all(g in ids for g in gotos):
                raise WorkflowDefinitionError(f"条件节点 {node['id']} 的分支指向不存在的节点")
        if kind == "parallel":
            for branch in node.get("branches", []):
                if not branch or not all(b in ids for b in branch):
                    raise WorkflowDefinitionError(f"并行节点 {node['id']} 的分支不合法")
        nxt = node.get("next", [])
        nxt = [nxt] if isinstance(nxt, str) else nxt
        if not all(x in ids for x in nxt):
            raise WorkflowDefinitionError(f"节点 {node['id']} 的连线指向不存在的节点")
    return {n["id"]: n for n in nodes}


def compile_workflow(
    definition: dict,
    roles: dict[int, Role],
    model_factory,
    workspace,
    variables: dict | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    emit: Emit | None = None,
) -> "StateGraph":
    """把工作流定义编译成 LangGraph 状态图。

    ``roles`` 是角色 ID 到角色对象的映射（必须属于当前用户）；
    ``model_factory(role)`` 为角色创建模型；``workspace`` 是文件工具的工作区；
    ``checkpointer`` 传入后支持人工介入暂停和续跑；
    ``emit(事件类型, **数据)`` 在每个节点开始、角色发言、工具调用和条件分支时被调用，用于实时推送进度。
    """
    index = _validate(definition, roles)
    ctx = _Context(roles, model_factory, workspace, variables or {}, emit)
    ctx.nodes = index
    for node_id, node in index.items():
        nxt = node.get("next", [])
        ctx.next_of[node_id] = [nxt] if isinstance(nxt, str) else list(nxt)

    graph = StateGraph(GraphState)
    for node_id, node in index.items():
        graph.add_node(node_id, _make_node(node_id, ctx))
    graph.set_entry_point(definition["start"])

    for node_id, node in index.items():
        targets = ctx.next_of[node_id]
        if node["type"] == "condition":
            # 条件节点不靠 next 连线，分支目标全部来自规则和默认分支。
            def route(state: GraphState) -> str:
                if state.get("status") in {"loop_detected", "step_limit"}:
                    return END
                return state.get("branch", "__end__")
            gotos = [r["goto"] for r in node.get("rules", [])]
            if node.get("default_goto") is not None and node["default_goto"] not in gotos:
                gotos.append(node["default_goto"])
            graph.add_conditional_edges(node_id, route, {g: g for g in gotos} | {"__end__": END})
        elif node["type"] == "end" or not targets:
            graph.add_edge(node_id, END)
        else:
            router = _route_role(node_id, ctx) if node["type"] == "role" else _route_plain(node_id, ctx)
            graph.add_conditional_edges(node_id, router, {t: t for t in targets} | {"__end__": END})

    return graph.compile(checkpointer=checkpointer)


def initial_state(requirement: str) -> GraphState:
    """构造一次运行的初始状态：把需求当作第一个角色的输入。"""
    return {"turns": [], "output": requirement, "steps": 0, "status": "running", "rounds": {}}
