"""大模型客户端：全项目统一在这里创建模型实例。

角色可以指定自己的模型名称；未指定时使用系统默认模型。
接口地址兼容 OpenAI 协议（OpenAI、DeepSeek 等），由 LLM_BASE_URL 决定。
"""

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.core.config import get_settings


def is_llm_configured() -> bool:
    """是否已配置大模型密钥；未配置时试运行只能用预览模式。"""
    return bool(get_settings().LLM_API_KEY)


def create_chat_model(model_name: str = "", temperature: float | None = None) -> BaseChatModel:
    """按角色配置创建模型实例。

    ``model_name`` 为空表示使用系统默认模型；``temperature`` 为空时用系统默认值。
    """
    settings = get_settings()
    return ChatOpenAI(
        model=model_name or settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL or None,
        temperature=settings.LLM_TEMPERATURE if temperature is None else temperature,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=2,
    )
