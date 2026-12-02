"""Server-side ChatGPT and Grok calls. Keys never leave this process."""
from __future__ import annotations

import httpx


PICK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "picks": {
            "type": "array",
            "maxItems": 2,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "reason"],
            },
        },
    },
    "required": ["picks"],
}

_MESSAGES = {
    "openai": {
        "missing_key": "Ключ OpenAI не настроен на сервере.",
        "unauthorized": "Ключ ChatGPT отклонён. Проверьте OPENAI_API_KEY на сервере.",
        "rate_limited": "У ChatGPT закончился лимит или баланс. Попробуйте позже.",
        "timeout": "ChatGPT не ответил вовремя.",
        "unavailable": "ChatGPT временно недоступен.",
        "invalid_response": "ChatGPT вернул неподходящий ответ.",
        "truncated": "ChatGPT не успел закончить ответ: рассуждение упёрлось в лимит токенов. Прошлая подборка сохранена.",
        "refusal": "ChatGPT отказался составить подборку. Прошлая подборка сохранена.",
        "interrupted": "Подбор ChatGPT прервался при перезапуске. Повторный запрос не отправлялся.",
        "daily_limit": "На сегодня лимит подборок ChatGPT исчерпан.",
    },
    "xai": {
        "missing_key": "Ключ xAI не настроен на сервере.",
        "unauthorized": "Ключ Grok отклонён. Проверьте XAI_API_KEY на сервере.",
        "rate_limited": "У Grok закончился лимит или баланс. Попробуйте позже.",
        "timeout": "Grok не ответил вовремя.",
        "unavailable": "Grok временно недоступен.",
        "invalid_response": "Grok вернул неподходящий ответ.",
        "truncated": "Grok не успел закончить ответ: рассуждение упёрлось в лимит токенов. Прошлая подборка сохранена.",
        "refusal": "Grok отказался составить подборку. Прошлая подборка сохранена.",
        "interrupted": "Подбор Grok прервался при перезапуске. Повторный запрос не отправлялся.",
        "daily_limit": "На сегодня лимит подборок Grok исчерпан.",
    },
}

# The first call stays at ChatCompletionsClient.max_completion_tokens. A retry
# after a length cutoff gets more room so reasoning does not eat the JSON.
RETRY_MAX_COMPLETION_TOKENS = 8192


class LLMError(Exception):
    """Safe Russian diagnostic. It never includes a key, prompt, or response body."""

    def __init__(self, code, message, *, finish_reason=None):
        super().__init__(message)
        self.code = code
        self.finish_reason = finish_reason or ""


class Completion:
    """Model text plus the finish metadata needed to explain an empty pick.

    ``content`` is the only field that may contain the model text. Logs must
    use the counters and ``finish_reason``, never ``content``.
    """

    def __init__(self, content, *, finish_reason=None, refusal=False,
                 completion_tokens=None, reasoning_tokens=None):
        self.content = content if isinstance(content, str) else ""
        self.finish_reason = str(finish_reason or "")
        self.refusal = bool(refusal)
        self.completion_tokens = completion_tokens
        self.reasoning_tokens = reasoning_tokens


def is_truncated(finish_reason):
    text = str(finish_reason or "").casefold().replace("-", "_")
    return "length" in text or "max_token" in text


def as_completion(raw):
    if isinstance(raw, Completion):
        return raw
    return Completion(raw if isinstance(raw, str) else "", finish_reason="stop")


def _optional_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _rejects_reasoning_none(model):
    name = str(model or "").strip()
    return name == "gpt-6.2-sol" or name.startswith("gpt-6.2-sol-")


def user_message(source, code):
    table = _MESSAGES.get(source) or _MESSAGES["openai"]
    return table.get(code) or table["unavailable"]


class ChatCompletionsClient:
    """OpenAI-compatible chat completions with a strict JSON schema."""

    # Reasoning tokens count against this cap and are billed as output tokens.
    # Medium effort on a short JSON answer needs room beyond the visible reply.
    max_completion_tokens = 4096

    def __init__(self, *, source, api_key, model, url, reasoning_effort="medium", timeout=180, transport=None):
        self.source = source
        self.api_key = api_key or ""
        self.model = model
        self.url = url
        self.reasoning_effort = reasoning_effort or ""
        self.timeout = timeout
        self.transport = transport

    def configured(self):
        return bool(self.api_key)

    async def complete(self, system, user, *, max_completion_tokens=None):
        if not self.api_key:
            raise LLMError("missing_key", user_message(self.source, "missing_key"))
        if (self.reasoning_effort == "none" and self.source == "openai"
                and _rejects_reasoning_none(self.model)):
            raise LLMError(
                "unavailable",
                "Модель ChatGPT не принимает уровень рассуждения none. "
                "Укажите medium или выше в OPENAI_REASONING_EFFORT.")
        limit = _optional_int(max_completion_tokens) or self.max_completion_tokens
        body = {
            "model": self.model,
            "max_completion_tokens": limit,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "anime_picks", "strict": True, "schema": PICK_SCHEMA},
            },
        }
        # A custom temperature is rejected by several reasoning models. Keep it
        # only when reasoning is explicitly turned off.
        if self.reasoning_effort and self.reasoning_effort != "none":
            body["reasoning_effort"] = self.reasoning_effort
        else:
            body["temperature"] = 0.2
            if self.reasoning_effort == "none":
                body["reasoning_effort"] = "none"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        # Connect should fail quickly. Reading the body may take as long as the
        # reasoning effort needs; the Mini App request itself already returned.
        timeout = httpx.Timeout(self.timeout, connect=20)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self.transport) as client:
                response = await client.post(self.url, json=body, headers=headers)
        except httpx.TimeoutException:
            raise LLMError("timeout", user_message(self.source, "timeout")) from None
        except httpx.HTTPError:
            raise LLMError("unavailable", user_message(self.source, "unavailable")) from None
        self._raise_for_status(response)
        return self._content(response)

    def _raise_for_status(self, response):
        status = response.status_code
        if status < 400:
            return
        error_code = ""
        try:
            payload = response.json()
            error = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(error, dict):
                error_code = str(error.get("code") or error.get("type") or "").casefold()
        except (TypeError, ValueError):
            error_code = ""
        if status in (401, 403):
            raise LLMError("unauthorized", user_message(self.source, "unauthorized"))
        if status in (402, 429) or any(token in error_code for token in ("insufficient", "quota", "billing", "credit")):
            raise LLMError("rate_limited", user_message(self.source, "rate_limited"))
        raise LLMError("unavailable", user_message(self.source, "unavailable"))

    def _content(self, response):
        try:
            payload = response.json()
        except ValueError:
            raise LLMError("invalid_response", user_message(self.source, "invalid_response")) from None
        if not isinstance(payload, dict):
            raise LLMError("invalid_response", user_message(self.source, "invalid_response"))
        choices = payload.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
        message = choice.get("message") if isinstance(choice, dict) else None
        finish_reason = str(choice.get("finish_reason") or "") if isinstance(choice, dict) else ""
        if not isinstance(message, dict) or message.get("refusal"):
            code = "refusal" if isinstance(message, dict) and message.get("refusal") else "invalid_response"
            raise LLMError(code, user_message(self.source, code), finish_reason=finish_reason)
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        details = usage.get("completion_tokens_details") if isinstance(usage.get("completion_tokens_details"), dict) else {}
        reasoning_tokens = _optional_int(details.get("reasoning_tokens"))
        if reasoning_tokens is None:
            reasoning_tokens = _optional_int(usage.get("reasoning_tokens"))
        if not isinstance(content, str) or not content.strip():
            code = "truncated" if is_truncated(finish_reason) else "invalid_response"
            raise LLMError(code, user_message(self.source, code), finish_reason=finish_reason)
        return Completion(
            content, finish_reason=finish_reason,
            completion_tokens=_optional_int(usage.get("completion_tokens")),
            reasoning_tokens=reasoning_tokens)
