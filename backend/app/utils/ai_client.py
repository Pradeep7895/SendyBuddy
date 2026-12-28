import json
from typing import List, Dict, Any, Optional
from openai import OpenAI, APIConnectionError, RateLimitError, APIError
from backend.app.core.config import settings
from backend.app.core.logger import logger
from backend.app.core.exceptions import AIUnavailableError
from backend.app.core.ai_privacy import approved_destination, external_ai_allowed
import httpx

class GenerativeEngineClient:
    """
    Client for interacting with the company's Generative Engine OpenAI-compatible API.
    Handles authentication, proxy URL configuration, timeouts, and structured JSON output.
    """
    def __init__(self):
        self.base_url = settings.GENERATIVE_ENGINE_URL
        self.api_key = settings.GENERATIVE_ENGINE_API_KEY
        self.model = settings.GENERATIVE_ENGINE_MODEL
        self._client: Optional[OpenAI] = None
        self._init_client()

    def _init_client(self):
        """Initializes the OpenAI client with company generative engine credentials."""
        if not approved_destination():
            logger.warning("No GENERATIVE_ENGINE_API_KEY provided in .env. AI calls will fall back to regex/heuristics.")
            self._client = None
            return

        try:
            self._client = OpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=15.0,
                http_client=httpx.Client(follow_redirects=False)
            )
            logger.info('Generative Engine client initialized')
        except Exception as e:
            logger.error('Failed to initialize OpenAI client for Generative Engine')
            self._client = None

    def is_configured(self) -> bool:
        """Returns True if the client is initialized with an API key."""
        return self._client is not None and approved_destination() is not None

    def generate(
        self,
        messages: List[Dict[str, str]],
        json_output: bool = False,
        temperature: float = 0.2,
        max_tokens: int = 1500
    ) -> str:
        """
        Executes a chat completion call.
        Raises AIUnavailableError on failure so caller can trigger regex fallback.
        """
        if not external_ai_allowed() or not self._client or self.base_url != settings.GENERATIVE_ENGINE_URL:
            raise AIUnavailableError("Generative Engine client is not configured (missing API key).")

        try:
            kwargs: Dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens
            }
            if json_output:
                kwargs["response_format"] = {"type": "json_object"}

            response = self._client.chat.completions.create(**kwargs)
            choice = response.choices[0]
            content = choice.message.content or ""
            return content.strip()

        except (APIConnectionError, RateLimitError, APIError, Exception) as e:
            logger.error('Generative Engine API failure encountered')
            raise AIUnavailableError("Generative engine unreachable.") from None

    def generate_json(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.2
    ) -> Dict[str, Any]:
        """Executes a completion call and parses JSON response."""
        raw_text = self.generate(messages=messages, json_output=True, temperature=temperature)
        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as decode_err:
            logger.error('Failed to parse JSON response from Generative Engine')
            raise AIUnavailableError("Invalid JSON returned by Generative Engine.") from decode_err

ai_client = GenerativeEngineClient()

