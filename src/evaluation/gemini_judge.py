"""Gemini LLM-as-Judge Adapter for DeepEval Evaluation with Key Pool Rotation.

Adheres to repository architectural constraint: Google Gemini is the only LLM provider.
Integrates deterministic multi-key rotation and quota-exhaustion recovery via GeminiKeyPool.
"""

import logging
from typing import Optional, Type, Union
from deepeval.models.base_model import DeepEvalBaseLLM
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from src.config import settings
from src.evaluation.key_pool import GeminiKeyPool, QuotaExhaustedError, get_key_pool

logger = logging.getLogger(__name__)


class GeminiJudge(DeepEvalBaseLLM):
    """DeepEval-compatible custom LLM judge using Google Gemini with deterministic key pool rotation."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        key_pool: Optional[GeminiKeyPool] = None,
        *args,
        **kwargs,
    ):
        self.model_name = model_name or settings.GEMINI_MODEL
        self.key_pool = key_pool or get_key_pool()
        self.last_used_slot: Optional[int] = None
        super().__init__(model=self.model_name, *args, **kwargs)

    def load_model(self) -> ChatGoogleGenerativeAI:
        """Initialize default Gemini chat model."""
        return ChatGoogleGenerativeAI(
            model=self.model_name,
            temperature=0.0,
        )

    def _get_model_for_slot(self, api_key: str) -> ChatGoogleGenerativeAI:
        """Create a model instance bound to a specific API key from the pool."""
        return ChatGoogleGenerativeAI(
            model=self.model_name,
            google_api_key=api_key,
            temperature=0.0,
        )

    def generate(self, prompt: str, schema: Optional[Type[BaseModel]] = None) -> Union[str, BaseModel]:
        """Synchronously generate evaluation verdict with automatic key rotation on quota exhaustion."""
        while self.key_pool.has_available_keys():
            slot, api_key = self.key_pool.get_next_key()
            self.last_used_slot = slot
            model = self._get_model_for_slot(api_key)

            try:
                if schema is not None:
                    structured_model = model.with_structured_output(schema)
                    return structured_model.invoke([HumanMessage(content=prompt)])

                response = model.invoke([HumanMessage(content=prompt)])
                return response.content if hasattr(response, "content") else str(response)

            except Exception as e:
                if self.key_pool.is_quota_error(e):
                    logger.warning(
                        f"Gemini judge hit quota exhaustion on key slot {slot}. Rotating to next key."
                    )
                    self.key_pool.mark_quota_exhausted(slot, str(e))
                    if not self.key_pool.has_available_keys():
                        raise QuotaExhaustedError(
                            "All configured Gemini API key slots are quota-exhausted."
                        ) from e
                    continue
                logger.error(f"GeminiJudge generate non-quota error on slot {slot}: {e}")
                raise e

        raise QuotaExhaustedError("No available Gemini API keys in pool.")

    async def a_generate(self, prompt: str, schema: Optional[Type[BaseModel]] = None) -> Union[str, BaseModel]:
        """Asynchronously generate evaluation verdict with automatic key rotation on quota exhaustion."""
        while self.key_pool.has_available_keys():
            slot, api_key = self.key_pool.get_next_key()
            self.last_used_slot = slot
            model = self._get_model_for_slot(api_key)

            try:
                if schema is not None:
                    structured_model = model.with_structured_output(schema)
                    return await structured_model.ainvoke([HumanMessage(content=prompt)])

                response = await model.ainvoke([HumanMessage(content=prompt)])
                return response.content if hasattr(response, "content") else str(response)

            except Exception as e:
                if self.key_pool.is_quota_error(e):
                    logger.warning(
                        f"Gemini judge hit quota exhaustion on key slot {slot} (async). Rotating to next key."
                    )
                    self.key_pool.mark_quota_exhausted(slot, str(e))
                    if not self.key_pool.has_available_keys():
                        raise QuotaExhaustedError(
                            "All configured Gemini API key slots are quota-exhausted."
                        ) from e
                    continue
                logger.error(f"GeminiJudge a_generate non-quota error on slot {slot}: {e}")
                raise e

        raise QuotaExhaustedError("No available Gemini API keys in pool.")

    def get_model_name(self) -> str:
        """Return configured model identifier."""
        return self.model_name
