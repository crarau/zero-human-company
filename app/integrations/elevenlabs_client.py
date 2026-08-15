"""ElevenLabs: turns approved ad copy into a voiceover.

Downstream of the engine, not part of it. Only called for recommendations that
already surfaced, so a dropped candidate never costs a TTS credit.
"""

from __future__ import annotations

import logging

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"


async def synthesize(text: str, *, voice_id: str | None = None) -> bytes | None:
    """Return MP3 bytes, or None when unconfigured.

    Returning None rather than raising keeps a missing API key from taking down
    a demo that does not depend on audio.
    """
    settings = get_settings()
    voice = voice_id or settings.elevenlabs_voice_id
    if not settings.elevenlabs_api_key or not voice:
        log.info("ElevenLabs unconfigured; skipping synthesis")
        return None

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            TTS_URL.format(voice_id=voice),
            headers={
                "xi-api-key": settings.elevenlabs_api_key,
                "Content-Type": "application/json",
            },
            json={
                "text": text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {"stability": 0.4, "similarity_boost": 0.75},
            },
        )
        if resp.status_code >= 400:
            log.warning("ElevenLabs failed: %s %s", resp.status_code, resp.text[:200])
            return None
        return resp.content
