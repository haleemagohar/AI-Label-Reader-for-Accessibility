"""OCR module: sends a label photo to the OCR.space web API and returns its text.

Steps:
1. Check the file (exists, supported type, really an image, big enough).
2. Turn it upright (phone photos store rotation in EXIF data) and shrink it below
   the API's 1 MB limit.
3. Send it to OCR.space asynchronously with httpx, retrying once on temporary errors.
4. Turn every kind of failure into an `OcrError` with a message a user understands.
"""
import asyncio
import io
import logging
from pathlib import Path
from typing import Any, Optional

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

import config

logger = logging.getLogger(__name__)

IMAGE_SIDE_LIMITS = (2400, 1800, 1400, 1000, 800)
JPEG_QUALITIES = (90, 75, 60)
WHITE_BACKGROUND = (255, 255, 255)
HTTP_SERVER_ERROR = 500
HTTP_FORBIDDEN = 403
HTTP_TOO_MANY_REQUESTS = 429
RATE_LIMIT_WORDS = ("maximum", "limit", "number of times", "too many")
INVALID_KEY_WORDS = ("api key", "apikey", "not valid", "invalid")
TEMPORARY_ERROR_WORDS = ("timed out", "timeout", "e101", "e500", "server busy")

ERROR_KIND_INPUT = "input"
ERROR_KIND_NETWORK = "network"
ERROR_KIND_RATE_LIMIT = "rate_limit"
ERROR_KIND_INVALID_KEY = "invalid_key"
ERROR_KIND_NO_TEXT = "no_text"
ERROR_KIND_SERVICE = "service"

RATE_LIMIT_MESSAGE = (
    "The free shared OCR key is busy right now (too many people are using it). "
    "Wait a minute and try again, or add your own free OCR.space key in Settings."
)
INVALID_KEY_MESSAGE = (
    "The OCR service did not accept the API key. Check the key in Settings, "
    "or clear it to use the shared demo key."
)


class OcrError(Exception):
    """Raised when text cannot be extracted from an image.

    `kind` says what went wrong (one of the ERROR_KIND_* values), so the interface
    and the tests can react to the type of problem, not just the text.
    """

    def __init__(self, message: str, kind: str = ERROR_KIND_SERVICE):
        super().__init__(message)
        self.kind = kind


# ---------- image preparation ----------

def validate_image_path(image_path: Path) -> None:
    """Check that the path exists, is a file, and has a supported extension."""
    if not image_path.is_file():
        raise OcrError(f"Image file not found: {image_path.name}", ERROR_KIND_INPUT)
    if image_path.suffix.lower() not in config.SUPPORTED_EXTENSIONS:
        supported = ", ".join(config.SUPPORTED_EXTENSIONS)
        raise OcrError(f"Unsupported file type. Please use one of: {supported}", ERROR_KIND_INPUT)


def load_upright_rgb_image(image_path: Path) -> Image.Image:
    """Open the image, rotate it the way the camera held it, and convert to RGB."""
    validate_image_path(image_path)
    try:
        with Image.open(image_path) as source_image:
            upright = ImageOps.exif_transpose(source_image)
            if upright.mode in ("RGBA", "LA", "P"):
                # Transparent areas would turn black; put the image on white instead.
                rgba_image = upright.convert("RGBA")
                background = Image.new("RGB", rgba_image.size, WHITE_BACKGROUND)
                background.paste(rgba_image, mask=rgba_image.getchannel("A"))
                rgb_image = background
            else:
                rgb_image = upright.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise OcrError("The file is not a readable image.", ERROR_KIND_INPUT) from error

    if min(rgb_image.size) < config.MIN_IMAGE_SIDE_PIXELS:
        raise OcrError("The image is too small to read. Use a bigger, closer photo.", ERROR_KIND_INPUT)
    return rgb_image


def prepare_image_bytes(image_path: Path) -> bytes:
    """Return JPEG bytes of the upright image, shrunk to fit the API size limit."""
    rgb_image = load_upright_rgb_image(image_path)
    for max_side in IMAGE_SIDE_LIMITS:
        resized = rgb_image.copy()
        resized.thumbnail((max_side, max_side))
        for quality in JPEG_QUALITIES:
            buffer = io.BytesIO()
            resized.save(buffer, format="JPEG", quality=quality)
            if buffer.tell() <= config.MAX_IMAGE_BYTES:
                return buffer.getvalue()
    raise OcrError("The image is too large to process. Try a smaller photo.", ERROR_KIND_INPUT)


# ---------- reading the API response ----------

def _join_error_message(raw_message: Any) -> str:
    if isinstance(raw_message, list):
        return " ".join(str(part) for part in raw_message if part)
    return str(raw_message or "")


def classify_service_message(message: str) -> OcrError:
    """Turn an OCR.space error text into an OcrError of the right kind."""
    lowered = message.lower()
    if any(word in lowered for word in RATE_LIMIT_WORDS):
        return OcrError(RATE_LIMIT_MESSAGE, ERROR_KIND_RATE_LIMIT)
    if any(word in lowered for word in INVALID_KEY_WORDS):
        return OcrError(INVALID_KEY_MESSAGE, ERROR_KIND_INVALID_KEY)
    return OcrError(f"The OCR service reported a problem: {message or 'unknown error'}",
                    ERROR_KIND_SERVICE)


def is_temporary_problem(error: OcrError) -> bool:
    """Problems that may go away if we simply try again."""
    if error.kind == ERROR_KIND_NETWORK:
        return True
    lowered = str(error).lower()
    return error.kind == ERROR_KIND_SERVICE and any(word in lowered for word in TEMPORARY_ERROR_WORDS)


def parse_response_text(response_data: Any) -> str:
    """Pull the recognised text out of an OCR.space JSON response."""
    if isinstance(response_data, str):  # OCR.space sometimes answers with a bare string
        raise classify_service_message(response_data)
    if not isinstance(response_data, dict):
        raise OcrError("The OCR service returned an unexpected answer.", ERROR_KIND_SERVICE)
    if response_data.get("IsErroredOnProcessing"):
        raise classify_service_message(_join_error_message(response_data.get("ErrorMessage")))

    results = response_data.get("ParsedResults") or []
    if not isinstance(results, list):
        raise OcrError("The OCR service returned an unexpected answer.", ERROR_KIND_SERVICE)
    text = "\n".join(
        str(result.get("ParsedText") or "") for result in results if isinstance(result, dict)
    ).strip()
    if not text:
        raise OcrError("No text was found in the photo. Try a clearer, well-lit, closer photo "
                       "with the label filling the picture.", ERROR_KIND_NO_TEXT)
    return text


def _decode_http_response(response: httpx.Response) -> Any:
    """Return the decoded JSON of a response, or raise a helpful OcrError."""
    if response.status_code in (HTTP_FORBIDDEN, HTTP_TOO_MANY_REQUESTS):
        raise classify_service_message(response.text or "limit reached")
    if response.status_code >= HTTP_SERVER_ERROR:
        raise OcrError("The OCR service is having problems (server error). Try again soon.",
                       ERROR_KIND_NETWORK)
    if response.status_code != httpx.codes.OK:
        raise OcrError(f"The OCR service answered with error {response.status_code}.",
                       ERROR_KIND_SERVICE)
    try:
        return response.json()
    except ValueError as error:
        raise OcrError("The OCR service returned an unreadable response.", ERROR_KIND_SERVICE) from error


# ---------- calling the API ----------

async def _post_image_once(
    image_bytes: bytes, api_key: str, transport: Optional[httpx.AsyncBaseTransport]
) -> str:
    form_data = {
        "apikey": api_key,
        "language": config.OCR_LANGUAGE,
        "OCREngine": config.OCR_ENGINE,
        "scale": "true",
        "detectOrientation": "true",
    }
    files = {"file": ("label.jpg", image_bytes, "image/jpeg")}
    try:
        async with httpx.AsyncClient(timeout=config.OCR_TIMEOUT_SECONDS, transport=transport) as client:
            response = await client.post(config.OCR_API_URL, data=form_data, files=files)
    except httpx.TimeoutException as error:
        raise OcrError("The OCR service took too long to respond.", ERROR_KIND_NETWORK) from error
    except httpx.HTTPError as error:
        raise OcrError("Could not reach the OCR service. Check your internet connection.",
                       ERROR_KIND_NETWORK) from error
    return parse_response_text(_decode_http_response(response))


async def extract_text(
    image_path: Path,
    api_key: str = config.DEMO_OCR_API_KEY,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    retry_delay_seconds: float = config.OCR_RETRY_DELAY_SECONDS,
) -> str:
    """Run OCR on the image and return the recognised text.

    `transport` lets the tests replace the real internet with a fake one.
    """
    image_bytes = prepare_image_bytes(image_path)
    last_error: Optional[OcrError] = None
    for attempt in range(1, config.OCR_MAX_ATTEMPTS + 1):
        try:
            text = await _post_image_once(image_bytes, api_key, transport)
            logger.info("OCR succeeded on attempt %d (%d characters)", attempt, len(text))
            return text
        except OcrError as error:
            last_error = error
            logger.warning("OCR attempt %d failed: %s (%s)", attempt, error, error.kind)
            if not is_temporary_problem(error) or attempt == config.OCR_MAX_ATTEMPTS:
                raise
            await asyncio.sleep(retry_delay_seconds)
    raise last_error or OcrError("OCR failed.")  # defensive: the loop always returns or raises
