"""工作流接口与图编译的测试：版本管理、定义校验、完整运行、人工介入与循环检测。"""

import pytest
from langchain_core.language_models.chat_models import SimpleChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.core.config import get_settings
from app.graph.checkpoint_store import reset_checkpointer
from app.main import app
from app.services import workflow_service
from tests.conftest import auth

pytestmark = pytest.mark.asyncio


class ScriptedModel(SimpleChatModel):
    """按角色名返回固定回复的假模型。"""

    replies: dict[str, str]
    calls: int = 0
    # 每次调用收到的系统提示词，供测试检查变量替换结果。
    prompts: list = []

    @property
    def _llm_type(self) -> str:
        """模型类型名称。"""
        return "scripted"

    def _call(self, messages, stop=None, run_manager=None, **kwargs) -> str:
        """抽象方法占位，ReAct 流程不走这里。"""
        return ""

    def bind_tools(self, tools, **kwargs):
        """返回自身。"""
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        """根据系统提示词里的角色标记选择回复。"""
        system = messages[0].content if messages else ""
        self.prompts.append(system)
        key = system.split("|")[0]
        self.calls += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.replies.get(key, "")))])


@pytest.fixture
def scripted(monkeypatch, tmp_path):
    """用假模型替换真实模型，并使用独立的数据目录和检查点存储。"""
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    reset_checkpointer()
    model = ScriptedModel(replies={})

    def factory(*args):
        """模型工厂：忽略模型名和温度参数，总是返回同一个假模型。"""
        return model

    monkeypatch.setattr(workflow_service, "create_chat_model", factory)
    yield model
    reset_checkpointer()


async def _role(client, token, name, **extra):
    """创建一个角色，提示词第一行是角色名，方便假模型识别。"""
    body = {"name": name, "display_name": name, "prompt": f"{name}|你是{name}", **extra}
    resp = await client.post("/api/roles", json=body, headers=auth(token))
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _project(client, token, description="做一个登录页"):
    resp = await client.post("/api/projects", json={"name": "p", "description": description}, headers=auth(token))
    return resp.json()["id"]


async def _workflow(client, token, definition, name="流程"):
    return await client.post("/api/workflows", json={"name": name, "definition": definition}, headers=auth(token))


async def test_workflow_crud_and_versions(client, token, scripted):
    """新建、保存新版本、读取版本、删除。"""
    a = await _role(client, token, "pm")
    definition = {"start": "n1", "nodes": [{"id": "n1", "type": "role", "role_id": a}]}
    created = await _workflow(client, token, definition)
    assert created.status_code == 201, created.text
    wf_id = created.json()["id"]
    assert created.json()["current_version"] == 1

    second = await client.post(
        f"/api/workflows/{wf_id}/versions", json={"name": "流程", "definition": definition}, headers=auth(token)
    )
    assert second.status_code == 201
    assert second.json()["version"] == 2
    versions = await client.get(f"/api/workflows/{wf_id}/versions", headers=auth(token))
    assert [v["version"] for v in versions.json()] == [2, 1]
    one = await client.get(f"/api/workflows/{wf_id}/versions/1", headers=auth(token))
    assert one.status_code == 200

    assert (await client.delete(f"/api/workflows/{wf_id}", headers=auth(token))).status_code == 204
    assert (await client.get(f"/api/workflows/{wf_id}", headers=auth(token))).status_code == 404


async def test_invalid_definition_is_rejected(client, token, scripted):
    """引用他人角色或结构不合法的定义返回 422。"""
    a = await _role(client, token, "pm")
    bad_role = await _workflow(client, token, {"start": "n1", "nodes": [{"id": "n1", "type": "role", "role_id": 999}]})
    assert bad_role.status_code == 422
    bad_edge = await _workflow(
        client, token, {"start": "n1", "nodes": [{"id": "n1", "type": "role", "role_id": a, "next": "ghost"}]}
    )
    assert bad_edge.status_code == 422
    no_start = await _workflow(client, token, {"start": "x", "nodes": [{"id": "n1", "type": "role", "role_id": a}]})
    assert no_start.status_code == 422


async def test_run_executes_chain(client, token, scripted):
    """两个角色串行：后一个角色收到前一个角色的输出，运行完成后有记录。"""
    scripted.replies = {"pm": "需求已澄清", "dev": "开发完成"}
    pm, dev = await _role(client, token, "pm"), await _role(client, token, "dev")
    definition = {
        "start": "n1",
        "nodes": [{"id": "n1", "type": "role", "role_id": pm, "next": "n2"}, {"id": "n2", "type": "role", "role_id": dev}],
    }
    wf = (await _workflow(client, token, definition)).json()["id"]
    project = await _project(client, token)
    run = await client.post(
        "/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers=auth(token)
    )
    assert run.status_code == 201, run.text
    data = run.json()
    assert data["status"] == "completed"
    assert [t["role"] for t in data["turns"]] == ["pm", "dev"]
    listed = await client.get(f"/api/workflows/runs?project_id={project}", headers=auth(token))
    assert [r["id"] for r in listed.json()] == [data["id"]], listed.text


async def test_condition_and_round_limit(client, token, scripted):
    """条件节点按输出选分支，回退次数用尽后走默认分支。"""
    scripted.replies = {"dev": "初版不通过", "reviewer": "结论：不通过"}
    dev, reviewer = await _role(client, token, "dev"), await _role(client, token, "reviewer")
    definition = {
        "start": "d",
        "nodes": [
            {"id": "d", "type": "role", "role_id": dev, "next": "c"},
            {
                "id": "c",
                "type": "condition",
                "rules": [{"contains": "不通过", "goto": "r"}],
                "default_goto": "e",
                "max_rounds": 2,
            },
            {"id": "r", "type": "role", "role_id": reviewer, "next": "c"},
            {"id": "e", "type": "end"},
        ],
    }
    wf = (await _workflow(client, token, definition)).json()["id"]
    project = await _project(client, token)
    run = await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers=auth(token))
    assert run.status_code == 201, run.text
    roles = [t["role"] for t in run.json()["turns"]]
    # 评审被打回两次后不再进入评审分支，运行正常结束。
    assert roles.count("reviewer") == 2
    assert run.json()["status"] == "completed"


async def test_human_interrupt_and_resume(client, token, scripted):
    """人工介入节点让运行暂停，提交输入后继续。"""
    scripted.replies = {"dev": "初版完成", "reviewer": "评审通过"}
    dev, reviewer = await _role(client, token, "dev"), await _role(client, token, "reviewer")
    definition = {
        "start": "d",
        "nodes": [
            {"id": "d", "type": "role", "role_id": dev, "next": "h"},
            {"id": "h", "type": "human", "prompt": "是否继续评审？", "next": "r"},
            {"id": "r", "type": "role", "role_id": reviewer},
        ],
    }
    wf = (await _workflow(client, token, definition)).json()["id"]
    project = await _project(client, token)
    run = await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers=auth(token))
    data = run.json()
    assert data["status"] == "interrupted"
    assert data["pending_prompt"] == "是否继续评审？"
    assert [t["role"] for t in data["turns"]] == ["dev"]

    # 不在暂停状态时不允许重复提交。
    resumed = await client.post(
        f"/api/workflows/runs/{data['id']}/resume", json={"input": "继续"}, headers=auth(token)
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "completed"
    assert [t["role"] for t in resumed.json()["turns"]] == ["dev", "user", "reviewer"]
    again = await client.post(
        f"/api/workflows/runs/{data['id']}/resume", json={"input": "x"}, headers=auth(token)
    )
    assert again.status_code == 400


async def test_loop_is_detected(client, token, scripted):
    """两个角色互相交接、输出永不变化时，运行以 loop_detected 结束。"""
    scripted.replies = {"a": "交给b", "b": "交给a"}
    a, b = await _role(client, token, "a"), await _role(client, token, "b")
    definition = {
        "start": "na",
        "nodes": [
            {"id": "na", "type": "role", "role_id": a, "next": "nb"},
            {"id": "nb", "type": "role", "role_id": b, "next": "na"},
        ],
    }
    wf = (await _workflow(client, token, definition)).json()["id"]
    project = await _project(client, token)
    run = await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers=auth(token))
    assert run.status_code == 201, run.text
    assert run.json()["status"] == "loop_detected"
    assert len(run.json()["turns"]) <= 8


async def test_parallel_branches(client, token, scripted):
    """并行节点的两条分支都执行，并汇合到下一节点。"""
    scripted.replies = {"be": "接口完成", "fe": "页面完成", "rev": "评审通过"}
    be, fe, rev = (
        await _role(client, token, "be"),
        await _role(client, token, "fe"),
        await _role(client, token, "rev"),
    )
    definition = {
        "start": "p",
        "nodes": [
            {
                "id": "p",
                "type": "parallel",
                "branches": [["b"], ["f"]],
                "next": "r",
            },
            {"id": "b", "type": "role", "role_id": be},
            {"id": "f", "type": "role", "role_id": fe},
            {"id": "r", "type": "role", "role_id": rev},
        ],
    }
    wf = (await _workflow(client, token, definition)).json()["id"]
    project = await _project(client, token)
    run = await client.post("/api/workflows/runs", json={"project_id": project, "workflow_id": wf}, headers=auth(token))
    assert run.status_code == 201, run.text
    roles = sorted(t["role"] for t in run.json()["turns"])
    assert roles == ["be", "fe", "rev"]
    assert run.json()["status"] == "completed"
