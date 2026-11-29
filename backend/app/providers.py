import hashlib
import json
from dataclasses import dataclass
from typing import Protocol

import requests

from app.inference_models import (
    GenerationRequest,
    InferenceError,
    ModelConfig,
    TokenUsage,
)

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
QUOTA_CODES = {
    "insufficient_quota",
    "credit_balance_exhausted",
    "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "organization_usage_limit_exceeded",
    "billing_hard_limit_reached",
}


@dataclass(frozen=True)
class ProviderResult:
    output: str
    usage: TokenUsage | None = None
    provider_model_id: str | None = None


class Provider(Protocol):
    def generate(
        self, request: GenerationRequest, model_config: ModelConfig
    ) -> ProviderResult: ...


class MockProvider:
    def generate(
        self, request: GenerationRequest, model_config: ModelConfig
    ) -> ProviderResult:
        material = json.dumps(
            [
                model_config.model_id,
                request.prompt,
                request.temperature,
                request.max_output_tokens,
            ],
            ensure_ascii=True,
        )
        digest = hashlib.sha256(material.encode()).hexdigest()[:16]
        return ProviderResult(output=f"[MOCK] {model_config.model_id} · {digest}")


def _retry_after(response: requests.Response) -> int | None:
    value = response.headers.get("Retry-After", "").strip()
    return (
        int(value) if value.isascii() and value.isdigit() and len(value) <= 8 else None
    )


def _rate_limit(response: requests.Response) -> InferenceError:
    try:
        payload = response.json()
        code = payload["error"]["code"]
    except (ValueError, TypeError, KeyError):
        code = None
    if isinstance(code, str) and code in QUOTA_CODES:
        return InferenceError(
            429, "provider_quota_exceeded", "OpenAI quota is exhausted."
        )
    return InferenceError(
        429,
        "provider_rate_limited",
        "OpenAI rate limited the request.",
        retryable=True,
        retry_after_seconds=_retry_after(response),
    )


def _token_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


class OpenAIProvider:
    def __init__(self, api_key: str, timeout_seconds: float):
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds

    def generate(
        self, request: GenerationRequest, model_config: ModelConfig
    ) -> ProviderResult:
        payload = {
            "model": model_config.model_id,
            "messages": [{"role": "user", "content": request.prompt}],
            "max_completion_tokens": request.max_output_tokens,
            "store": False,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        try:
            with requests.post(
                OPENAI_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
                timeout=self._timeout_seconds,
                allow_redirects=False,
            ) as response:
                return self._response(response)
        except requests.Timeout:
            raise InferenceError(
                504,
                "provider_timeout",
                "OpenAI did not respond in time.",
                retryable=True,
            ) from None
        except requests.RequestException:
            raise InferenceError(
                502, "provider_unavailable", "Could not reach OpenAI.", retryable=True
            ) from None

    def _response(self, response: requests.Response) -> ProviderResult:
        if response.status_code == 429:
            raise _rate_limit(response)
        if response.status_code != 200:
            raise InferenceError(
                502,
                "provider_error",
                "OpenAI rejected or failed the request.",
                retryable=response.status_code >= 500,
                retry_after_seconds=_retry_after(response)
                if response.status_code >= 500
                else None,
            )

        try:
            payload = response.json()
            output = payload["choices"][0]["message"].get("content")
            provider_model_id = payload.get("model")
            raw_usage = payload.get("usage")
        except (ValueError, AttributeError, IndexError, KeyError, TypeError):
            raise InferenceError(
                502,
                "invalid_provider_response",
                "OpenAI returned an unexpected response.",
            ) from None

        usage = None
        if isinstance(raw_usage, dict):
            input_tokens = _token_count(raw_usage.get("prompt_tokens"))
            output_tokens = _token_count(raw_usage.get("completion_tokens"))
            if input_tokens is not None or output_tokens is not None:
                usage = TokenUsage(
                    input_tokens=input_tokens, output_tokens=output_tokens
                )

        if not isinstance(output, str) or not output.strip():
            error = InferenceError(
                502, "provider_no_output", "OpenAI returned no text."
            )
            error.usage = usage
            error.provider_model_id = (
                provider_model_id if isinstance(provider_model_id, str) else None
            )
            raise error
        return ProviderResult(
            output=output,
            usage=usage,
            provider_model_id=provider_model_id
            if isinstance(provider_model_id, str)
            else None,
        )
