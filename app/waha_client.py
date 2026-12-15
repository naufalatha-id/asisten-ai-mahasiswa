"""Async client for communicating with the WAHA (WhatsApp HTTP API) gateway."""

import asyncio
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_REQUEST_TIMEOUT = 15.0


async def _post_waha(client: httpx.AsyncClient, endpoint: str, payload: dict) -> httpx.Response:
    base_url = settings.WAHA_API_URL.rstrip("/")
    url = f"{base_url}{endpoint}"
    headers = {}
    if settings.WAHA_API_KEY:
        headers["X-Api-Key"] = settings.WAHA_API_KEY
    response = await client.post(url, json=payload, headers=headers, timeout=_REQUEST_TIMEOUT)
    response.raise_for_status()
    return response


async def start_typing(chat_id: str) -> None:
    """Trigger WhatsApp 'typing...' indicator for the given chat."""
    try:
        async with httpx.AsyncClient() as client:
            await _post_waha(
                client,
                "/api/startTyping",
                {"session": settings.WAHA_SESSION, "chatId": chat_id},
            )
    except Exception as exc:
        logger.warning("Failed to start typing for %s: %s", chat_id, exc)


async def stop_typing(chat_id: str) -> None:
    """Stop WhatsApp 'typing...' indicator for the given chat."""
    try:
        async with httpx.AsyncClient() as client:
            await _post_waha(
                client,
                "/api/stopTyping",
                {"session": settings.WAHA_SESSION, "chatId": chat_id},
            )
    except Exception as exc:
        logger.warning("Failed to stop typing for %s: %s", chat_id, exc)


async def send_whatsapp_message(chat_id: str, text: str, simulate_typing: bool = True) -> bool:
    """Send a text message to a WhatsApp chat via WAHA with optional typing simulation."""
    try:
        async with httpx.AsyncClient() as client:
            if simulate_typing:
                try:
                    await _post_waha(
                        client,
                        "/api/startTyping",
                        {"session": settings.WAHA_SESSION, "chatId": chat_id},
                    )
                    await asyncio.sleep(0.6)
                except Exception as exc:
                    logger.debug("Typing simulation skipped for %s: %s", chat_id, exc)

            await _post_waha(
                client,
                "/api/sendText",
                {
                    "session": settings.WAHA_SESSION,
                    "chatId": chat_id,
                    "text": text,
                },
            )

            if simulate_typing:
                try:
                    await _post_waha(
                        client,
                        "/api/stopTyping",
                        {"session": settings.WAHA_SESSION, "chatId": chat_id},
                    )
                except Exception:
                    pass
        return True
    except Exception as exc:
        logger.error("Failed to send WhatsApp message to %s: %s", chat_id, exc)
        return False