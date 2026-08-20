import base64
import json
import logging
import re
import time
from typing import Optional

from openai import (
    APIConnectionError,
    APIError,
    OpenAI,
    RateLimitError,
)

from backend.config import settings

logger = logging.getLogger(__name__)

_client: Optional[OpenAI] = None


class VLMError(RuntimeError):
    """Raised when the vision/language model server cannot be reached."""


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            base_url=settings.VLM_BASE_URL,
            api_key=settings.VLM_API_KEY,
            timeout=settings.VLM_TIMEOUT,
            max_retries=0,
        )
    return _client


def chat(
    prompt: str,
    image_bytes: Optional[bytes] = None,
    system: Optional[str] = None,
    retries: int = 2,
) -> str:
    content: list[dict] = [{"type": "text", "text": prompt}]
    if image_bytes is not None:
        b64 = base64.b64encode(image_bytes).decode()
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            }
        )
    messages: list[dict] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": content})

    last_error: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            response = get_client().chat.completions.create(
                model=settings.VLM_MODEL_NAME,
                messages=messages,
                temperature=0.0,
                max_tokens=2048,
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
            return response.choices[0].message.content or ""
        except (APIConnectionError, RateLimitError, APIError) as exc:
            last_error = exc
            logger.warning(
                "VLM call failed (attempt %d/%d): %s",
                attempt + 1,
                retries + 1,
                exc,
            )
            if attempt < retries:
                time.sleep(1 + attempt)
        except Exception as exc:  # noqa: BLE001 - surface as VLMError
            last_error = exc
            logger.exception("Unexpected error during VLM call")
            break

    raise VLMError(
        f"The AI model server could not be reached: {last_error}. "
        "Check that your vLLM server is running and VLM_BASE_URL is correct."
    ) from last_error


def chat_json(
    prompt: str,
    image_bytes: Optional[bytes] = None,
    system: Optional[str] = None,
) -> Optional[dict]:
    text = chat(prompt, image_bytes, system)
    return extract_json(text)


def extract_json(text: str) -> Optional[dict]:
    if not text:
        return None
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return None


def to_float(value) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.\-]", "", value.strip())
        if not cleaned:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None