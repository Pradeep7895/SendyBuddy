from typing import Optional
from backend.app.core.config import settings
from langchain_openai import ChatOpenAI
from backend.app.core.logger import logger
from backend.app.core.ai_privacy import external_ai_allowed
import httpx

def get_llm(temperature: float = 0.1, timeout: float = 15.0) -> Optional[ChatOpenAI]:
    """
    Returns an initialized LangChain ChatOpenAI instance connected to
    the Generative Engine OpenAI gateway. Returns None if unconfigured.
    """
    if not external_ai_allowed():
        logger.warning("No GENERATIVE_ENGINE_API_KEY configured. Nodes will use deterministic fallback routines.")
        return None

    try:
        return ChatOpenAI(
            base_url=settings.GENERATIVE_ENGINE_URL,
            api_key=settings.GENERATIVE_ENGINE_API_KEY,
            model=settings.GENERATIVE_ENGINE_MODEL,
            temperature=temperature,
            timeout=timeout,
            max_retries=1,
            http_client=httpx.Client(follow_redirects=False),
            http_async_client=httpx.AsyncClient(follow_redirects=False)
        )
    except Exception as e:
        logger.error('Failed to create ChatOpenAI client')
        return None

