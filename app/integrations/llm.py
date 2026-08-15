"""One interface, two providers.

`anthropic` is the hosted default. `openai_compatible` covers Gemma on Ollama,
Groq, Together, or Fastino's Pioneer — anything that speaks /v1/chat/completions.
The engine only ever touches `complete` and `complete_json`, so swapping the
model at the hackathon costs one env var.
"""

from __future__ import annotations

import json
import logging
import re

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


class LLMError(RuntimeError):
    pass


async def complete(
    prompt: str,
    *,
    system: str | None = None,
    max_tokens: int = 2000,
    temperature: float = 0.4,
) -> str:
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        return await _complete_anthropic(
            prompt, system=system, max_tokens=max_tokens, temperature=temperature
        )
    return await _complete_openai_compatible(
        prompt, system=system, max_tokens=max_tokens, temperature=temperature
    )


async def complete_json(
    prompt: str,
    *,
    system: str | None = None,
    max_tokens: int = 2000,
    temperature: float = 0.2,
) -> dict | list:
    """Ask for JSON and actually get JSON.

    Models fence their output, prepend prose, or both. One repair attempt beats
    a crashed engine run mid-demo.
    """
    raw = await complete(
        prompt, system=system, max_tokens=max_tokens, temperature=temperature
    )
    try:
        return _parse_json(raw)
    except ValueError:
        log.warning("LLM returned unparseable JSON, attempting one repair pass")
        repaired = await complete(
            "Return ONLY the following as valid JSON, no prose, no code fence:\n\n"
            + raw,
            max_tokens=max_tokens,
            temperature=0.0,
        )
        return _parse_json(repaired)


def _parse_json(raw: str) -> dict | list:
    text = raw.strip()
    match = _JSON_BLOCK.search(text)
    if match:
        text = match.group(1).strip()
    else:
        start = min(
            (i for i in (text.find("{"), text.find("[")) if i != -1), default=-1
        )
        if start > 0:
            text = text[start:]
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not JSON: {text[:200]}") from exc


async def _complete_anthropic(
    prompt: str, *, system: str | None, max_tokens: int, temperature: float
) -> str:
    from anthropic import AsyncAnthropic

    settings = get_settings()
    if not settings.anthropic_api_key:
        raise LLMError("ANTHROPIC_API_KEY is not set")

    client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    kwargs: dict = {
        "model": settings.llm_model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system

    message = await client.messages.create(**kwargs)
    return "".join(block.text for block in message.content if block.type == "text")


async def _complete_openai_compatible(
    prompt: str, *, system: str | None, max_tokens: int, temperature: float
) -> str:
    settings = get_settings()
    if not settings.llm_base_url:
        raise LLMError("LLM_BASE_URL is required for the openai_compatible provider")

    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{settings.llm_base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json={
                "model": settings.llm_model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
        )
        resp.raise_for_status()
        data = resp.json()

    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as exc:
        raise LLMError(f"unexpected response shape: {data}") from exc
