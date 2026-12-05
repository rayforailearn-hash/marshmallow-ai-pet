"""Provider-agnostic PydanticAI Model factory (SDD §4.3, FR-C01).

Supports:
- `gemini` (Google Gemini via `GoogleModel` + `GoogleProvider`)
- `deepseek` (DeepSeek via `OpenAIChatModel` + `DeepSeekProvider`)
- `openai` (OpenAI via `OpenAIChatModel` + `OpenAIProvider`)
- `alibaba` (Alibaba Qwen/DashScope via `OpenAIChatModel` + `AlibabaProvider`)
- `ollama` (Local Ollama via `OpenAIChatModel` + `OllamaProvider`, no API key required)
- `openai_compatible` (Custom `base_url` via `OpenAIChatModel` + `OpenAICompatibleProvider`)

API keys are NEVER hardcoded; they are read exclusively from the environment
variable configured in `LLMSettings.api_key_env`.
"""

from __future__ import annotations

import logging
import os

from pydantic_ai.models import Model
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.alibaba import AlibabaProvider
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
from pydantic_ai.settings import ModelSettings

from ai_pet.config import LLMSettings

logger = logging.getLogger(__name__)

_DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434/v1"


def create_model(llm: LLMSettings) -> Model | str | None:
    """Create a configured PydanticAI `Model` from `LLMSettings`.

    Returns `None` gracefully (triggering offline Shiba fallback) when a cloud
    provider is missing its configured API key or when `openai_compatible` lacks
    a `base_url`.
    """
    provider_name = llm.provider
    model_name = llm.model.strip()
    if not model_name:
        logger.warning("LLM model name is empty; falling back to offline mode.")
        return None

    settings = ModelSettings(temperature=llm.temperature)

    try:
        if provider_name == "gemini":
            api_key = llm.get_api_key()
            if not api_key:
                logger.info(
                    "Missing API key in env '%s' for provider 'gemini'; using offline mode.",
                    llm.api_key_env,
                )
                return None
            provider = GoogleProvider(api_key=api_key, base_url=llm.base_url)
            return GoogleModel(model_name, provider=provider, settings=settings)

        if provider_name == "deepseek":
            api_key = llm.get_api_key()
            if not api_key:
                logger.info(
                    "Missing API key in env '%s' for provider 'deepseek'; using offline mode.",
                    llm.api_key_env,
                )
                return None
            provider = DeepSeekProvider(api_key=api_key, base_url=llm.base_url)
            return OpenAIChatModel(model_name, provider=provider, settings=settings)

        if provider_name == "openai":
            api_key = llm.get_api_key()
            if not api_key:
                logger.info(
                    "Missing API key in env '%s' for provider 'openai'; using offline mode.",
                    llm.api_key_env,
                )
                return None
            provider = OpenAIProvider(api_key=api_key, base_url=llm.base_url)
            return OpenAIChatModel(model_name, provider=provider, settings=settings)

        if provider_name == "alibaba":
            api_key = llm.get_api_key()
            if not api_key:
                logger.info(
                    "Missing API key in env '%s' for provider 'alibaba'; using offline mode.",
                    llm.api_key_env,
                )
                return None
            provider = AlibabaProvider(api_key=api_key, base_url=llm.base_url)
            return OpenAIChatModel(model_name, provider=provider, settings=settings)

        if provider_name == "ollama":
            base_url = llm.base_url or os.getenv("OLLAMA_BASE_URL") or _DEFAULT_OLLAMA_BASE_URL
            api_key = llm.get_api_key()
            provider = OllamaProvider(base_url=base_url, api_key=api_key)
            return OpenAIChatModel(model_name, provider=provider, settings=settings)

        if provider_name == "openai_compatible":
            if not llm.base_url:
                logger.warning(
                    "Provider 'openai_compatible' requires `base_url`; using offline mode."
                )
                return None
            api_key = llm.get_api_key()
            provider = OpenAICompatibleProvider(
                name="openai_compatible",
                base_url=llm.base_url,
                api_key=api_key,
            )
            return OpenAIChatModel(model_name, provider=provider, settings=settings)

        logger.warning("Unsupported LLM provider %r; using offline mode.", provider_name)
        return None
    except Exception:
        logger.exception(
            "Failed to initialize PydanticAI model for provider=%r model=%r",
            provider_name,
            model_name,
        )
        return None


__all__ = [
    "create_model",
]
