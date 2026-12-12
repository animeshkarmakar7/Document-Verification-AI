from __future__ import annotations

import json
import logging
from typing import Any, Type

from pydantic import BaseModel, ValidationError

from app.config.settings import settings

logger = logging.getLogger(__name__)


class LLMUnavailableError(Exception):
    pass


class LLMRouter:
    def __init__(
        self,
        groq_api_key: str | None = None,
        groq_model: str | None = None,
        groq_client: Any = None,
    ) -> None:
        self._groq_api_key = groq_api_key if groq_api_key is not None else settings.GROQ_API_KEY
        self._groq_model = groq_model or settings.GROQ_MODEL
        self._groq_client = groq_client

    @property
    def groq_client(self) -> Any:
        if self._groq_client is None and self._groq_api_key:
            try:
                from groq import Groq

                self._groq_client = Groq(api_key=self._groq_api_key)
            except Exception as exc:
                logger.warning("Could not initialize Groq client: %s", exc)
        return self._groq_client

    @groq_client.setter
    def groq_client(self, value: Any) -> None:
        self._groq_client = value

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        client = self.groq_client
        if client is None:
            raise LLMUnavailableError("GROQ_API_KEY is required for LLM generation.")

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        try:
            response = client.chat.completions.create(
                model=self._groq_model,
                messages=messages,
                temperature=temperature,
            )
        except Exception as exc:
            raise LLMUnavailableError(f"Groq generation failed: {exc}") from exc

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise LLMUnavailableError("Groq returned an empty response.")
        return content

    def generate_structured(
        self,
        prompt: str,
        schema: Type[BaseModel],
        system: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        json_instructions = (
            "Return only a valid JSON object matching this schema. Do not include markdown or extra text.\n"
            f"Schema: {schema_json}"
        )
        structured_prompt = f"{prompt}\n\n{json_instructions}"
        client = self.groq_client
        if client is None:
            raise LLMUnavailableError("GROQ_API_KEY is required for structured LLM generation.")

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": structured_prompt})

        try:
            response = client.chat.completions.create(
                model=self._groq_model,
                messages=messages,
                temperature=temperature,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content if response.choices else None
            if not content:
                raise ValueError("Groq returned an empty structured response.")
            return schema.model_validate_json(content)
        except Exception as first_error:
            error_text = str(first_error).casefold()
            malformed_output = (
                isinstance(first_error, (ValidationError, ValueError))
                or "json_validate_failed" in error_text
                or "failed to validate json" in error_text
            )
            if not malformed_output:
                raise LLMUnavailableError(
                    f"Groq structured generation failed: {first_error}"
                ) from first_error

            logger.warning(
                "Groq returned malformed structured output for %s; retrying once.",
                schema.__name__,
            )
            retry_messages = list(messages)
            retry_messages[-1] = {
                "role": "user",
                "content": (
                    f"{structured_prompt}\n\n"
                    "Retry: the previous response was not valid JSON for the schema. "
                    "Return a complete JSON object with all required fields, correct types, "
                    "and no markdown or surrounding text."
                ),
            }
            try:
                response = client.chat.completions.create(
                    model=self._groq_model,
                    messages=retry_messages,
                    temperature=temperature,
                    response_format={"type": "json_object"},
                )
                content = response.choices[0].message.content if response.choices else None
                if not content:
                    raise ValueError("Groq returned an empty structured response on retry.")
                return schema.model_validate_json(content)
            except Exception as retry_error:
                raise LLMUnavailableError(
                    f"Groq structured generation failed after one malformed-output retry: {retry_error}"
                ) from retry_error

    def active_backend(self) -> str:
        if self.groq_client is not None:
            return "groq"
        return "none"
