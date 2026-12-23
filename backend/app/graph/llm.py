from typing import Optional
from backend.app.core.config import settings
from langchain_openai import ChatOpenAI
from backend.app.core.logger import logger

def get_llm(temperature: float = 0.1, timeout: float = 15.0) -> Optional[ChatOpenAI]:
    """
    Returns an initialized LangChain ChatOpenAI instance connected to
    the Generative Engine OpenAI gateway. Returns None if unconfigured.
    """
    if not settings.GENERATIVE_ENGINE_API_KEY or not settings.GENERATIVE_ENGINE_API_KEY.strip():
        logger.warning("No GENERATIVE_ENGINE_API_KEY configured. Nodes will use deterministic fallback routines.")
        return None

    try:
        return ChatOpenAI(
            base_url=settings.GENERATIVE_ENGINE_URL,
            api_key=settings.GENERATIVE_ENGINE_API_KEY,
            model=settings.GENERATIVE_ENGINE_MODEL,
            temperature=temperature,
            timeout=timeout,
            max_retries=1
        )
    except Exception as e:
        logger.error('Failed to create ChatOpenAI client')
        return None

