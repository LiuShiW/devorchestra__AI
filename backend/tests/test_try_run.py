"""试运行接口的测试：预览模式，以及用假模型跑完整的工具调用流程。"""

import pytest
from langchain_core.language_models.chat_models import SimpleChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.api import roles as roles_api
from app.core.config import get_settings
from app.main import app
from tests.conftest import auth

pytestmark = pytest.mark.asyncio


class FakeChatModel(SimpleChatModel):
    """按顺序返回预设消息的假模型，测试时不产生真实的模型调用。"""

    @property
    def _llm_type(self) -> str:
        """模型类型名称。"""
        return "fake"

    def _call(self, messages, stop=None, run_manager=None, **kwargs) -> str:
        """SimpleChatModel 要求实现的抽象方法；ReAct Agent 走 _generate，这里返回空串。"""
        return ""

    def bind_tools(self, tools, **kwargs):
        """预置的 ReAct Agent 会调用 bind_tools；假模型直接返回自身。"""
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        """根据已有消息决定下一条回复：有工具结果就总结，否则先调用写文件工具。"""
        last = messages[-1]
        if isinstance(last, HumanMessage):
            message = AIMessage(
                content="",
                tool_calls=[{"id": "call_1", "name": "write_file", "args": {"path": "notes.txt", "content": "ok"}}],
            )
        else:
            message = AIMessage(content="已完成，需要用户确认")
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture
def fake_model(monkeypatch):
    """把「为角色创建模型」替换为假模型，并设置 API 密钥和独立数据目录。"""

    async def override(role):
        return FakeChatModel()

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(roles_api, "_get_model_for_role", override)
    return override


async def test_try_run_preview(client, token, session):
    """预览模式不调用模型，返回渲染后的提示词和工具列表。"""
    project = await client.post("/api/projects", json={"name": "demo", "description": "做登录页"}, headers=auth(token))
    role = await client.post(
        "/api/roles",
        json={
            "name": "pm",
            "display_name": "产品",
            "prompt": "需求：{{project.name}}；{{project.requirement}}；备注：{{context.rag}}；{{unknown}}",
            "tools": ["read_file"],
        },
        headers=auth(token),
    )
    response = await client.post(
        f"/api/roles/{role.json()['id']}/try-run",
        json={"input": "开始", "project_id": project.json()["id"], "preview": True},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["system_prompt"] == "需求：demo；做登录页；备注：；{{unknown}}"
    assert data["tools"] == ["read_file"]
    assert data["missing_variables"] == ["unknown"]


async def test_try_run_without_key_returns_400(client, token, monkeypatch):
    """未配置模型密钥时，正常模式的试运行返回 400。"""
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    role = await client.post("/api/roles", json={"name": "pm", "display_name": "产品"}, headers=auth(token))
    response = await client.post(f"/api/roles/{role.json()['id']}/try-run", json={"input": "开始"}, headers=auth(token))
    assert response.status_code == 400


async def test_try_run_records_tool_steps(client, token, fake_model, tmp_path, monkeypatch):
    """正常模式返回最终回复、工具调用记录、命中的结束词和 token 数。"""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    role = await client.post(
        "/api/roles",
        json={"name": "dev", "display_name": "开发", "tools": ["write_file"], "stop_words": ["需要用户确认"]},
        headers=auth(token),
    )
    response = await client.post(f"/api/roles/{role.json()['id']}/try-run", json={"input": "写个文件"}, headers=auth(token))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["content"] == "已完成，需要用户确认"
    assert data["stopped_by"] == "需要用户确认"
    assert data["steps"] == [
        {"tool": "write_file", "input": "{'path': 'notes.txt', 'content': 'ok'}", "output": "已写入 notes.txt（2 个字符）"}
    ]
    # 文件确实写进了该角色的草稿工作区。
    scratch = tmp_path / "data" / "try_runs" / "1" / str(role.json()["id"])
    assert (scratch / "notes.txt").read_text(encoding="utf-8") == "ok"


async def test_try_run_rejects_other_users_project(client, token):
    """不能用别人的项目做试运行。"""
    resp = await client.post("/api/auth/register", json={"username": "bob", "password": "secret-password"})
    other = await client.post("/api/projects", json={"name": "theirs"}, headers=auth(resp.json()["access_token"]))
    role = await client.post("/api/roles", json={"name": "pm", "display_name": "产品"}, headers=auth(token))
    response = await client.post(
        f"/api/roles/{role.json()['id']}/try-run", json={"input": "x", "project_id": other.json()["id"]}, headers=auth(token)
    )
    assert response.status_code == 404
