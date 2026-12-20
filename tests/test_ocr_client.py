"""OCR client tests. The OCR.space API is replaced by a fake transport."""
import asyncio
import io
import os

import httpx
import pytest
from PIL import Image

import config
from ocr.ocr_client import (
    ERROR_KIND_INPUT,
    ERROR_KIND_INVALID_KEY,
    ERROR_KIND_NETWORK,
    ERROR_KIND_NO_TEXT,
    ERROR_KIND_RATE_LIMIT,
    OcrError,
    extract_text,
    load_upright_rgb_image,
    parse_response_text,
    prepare_image_bytes,
    validate_image_path,
)

EXIF_ORIENTATION_TAG = 0x0112
ROTATE_90_CLOCKWISE = 6


def make_image(path, size=(300, 200), mode="RGB", colour=(200, 50, 50), orientation=None):
    image = Image.new(mode, size, colour)
    if orientation is None:
        image.save(path)
    else:
        exif = Image.Exif()
        exif[EXIF_ORIENTATION_TAG] = orientation
        image.save(path, exif=exif)
    return path


def ocr_reply(text="Ingredients: Sugar"):
    return {"ParsedResults": [{"ParsedText": text}], "IsErroredOnProcessing": False}


# ---------- checking and preparing the image ----------

def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(OcrError) as error:
        validate_image_path(tmp_path / "missing.jpg")
    assert error.value.kind == ERROR_KIND_INPUT


def test_unsupported_extension_is_rejected(tmp_path):
    text_file = tmp_path / "notes.txt"
    text_file.write_text("hello")
    with pytest.raises(OcrError, match="Unsupported file type"):
        validate_image_path(text_file)


def test_a_text_file_renamed_to_jpg_is_rejected(tmp_path):
    fake = tmp_path / "fake.jpg"
    fake.write_text("not really an image")
    with pytest.raises(OcrError, match="not a readable image"):
        prepare_image_bytes(fake)


def test_tiny_images_are_rejected(tmp_path):
    with pytest.raises(OcrError, match="too small"):
        prepare_image_bytes(make_image(tmp_path / "tiny.png", size=(20, 20)))


def test_phone_photo_rotation_is_applied(tmp_path):
    """A phone photo stored sideways with an EXIF 'rotate' flag must reach the OCR upright."""
    photo = make_image(tmp_path / "phone.jpg", size=(300, 200), orientation=ROTATE_90_CLOCKWISE)
    assert load_upright_rgb_image(photo).size == (200, 300)


def test_transparent_png_gets_a_white_background(tmp_path):
    png = make_image(tmp_path / "clear.png", mode="RGBA", colour=(0, 0, 0, 0))
    assert load_upright_rgb_image(png).getpixel((10, 10)) == (255, 255, 255)


def test_large_images_are_shrunk_below_the_api_limit(tmp_path):
    big = tmp_path / "big.png"
    Image.frombytes("RGB", (3000, 3000), os.urandom(3000 * 3000 * 3)).save(big)  # noise does not compress
    assert os.path.getsize(big) > config.MAX_IMAGE_BYTES
    prepared = prepare_image_bytes(big)
    assert len(prepared) <= config.MAX_IMAGE_BYTES
    assert Image.open(io.BytesIO(prepared)).format == "JPEG"


# ---------- reading API answers ----------

def test_parse_response_returns_text():
    assert parse_response_text(ocr_reply("Sugar, Salt")) == "Sugar, Salt"


def test_parse_response_joins_several_pages():
    reply = {"ParsedResults": [{"ParsedText": "Page one"}, {"ParsedText": "Page two"}]}
    assert parse_response_text(reply) == "Page one\nPage two"


def test_parse_response_with_no_text_raises():
    with pytest.raises(OcrError) as error:
        parse_response_text({"ParsedResults": [{"ParsedText": "  "}]})
    assert error.value.kind == ERROR_KIND_NO_TEXT


def test_parse_response_with_api_error_raises():
    response = {"IsErroredOnProcessing": True, "ErrorMessage": ["Bad thing happened"]}
    with pytest.raises(OcrError, match="Bad thing happened"):
        parse_response_text(response)


@pytest.mark.parametrize("answer, expected_kind", [
    ("You may only perform this action upto maximum 180 number of times within 3600 seconds",
     ERROR_KIND_RATE_LIMIT),
    ({"IsErroredOnProcessing": True, "ErrorMessage": ["The API key is invalid"]}, ERROR_KIND_INVALID_KEY),
    ("The API key is invalid", ERROR_KIND_INVALID_KEY),
])
def test_rate_limit_and_bad_key_get_clear_messages(answer, expected_kind):
    with pytest.raises(OcrError) as error:
        parse_response_text(answer)
    assert error.value.kind == expected_kind
    assert "Settings" in str(error.value)


@pytest.mark.parametrize("answer", [None, 42, ["list"], {"ParsedResults": "oops"}])
def test_strange_answers_do_not_crash(answer):
    with pytest.raises(OcrError):
        parse_response_text(answer)


# ---------- calling the (fake) API ----------

def run_ocr(tmp_path, handler, **options):
    image = make_image(tmp_path / "label.png")
    return asyncio.run(extract_text(image, transport=httpx.MockTransport(handler), retry_delay_seconds=0,
                                    **options))


def test_successful_ocr_sends_the_key_and_returns_text(tmp_path):
    seen = {}

    def handler(request):
        seen["body"] = request.content
        return httpx.Response(200, json=ocr_reply("Hello label"))

    assert run_ocr(tmp_path, handler, api_key="my-own-key") == "Hello label"
    assert b"my-own-key" in seen["body"] and b"detectOrientation" in seen["body"]


def test_rate_limited_answer_with_http_403(tmp_path):
    def handler(request):
        return httpx.Response(403, text="You may only perform this action upto maximum 10 number of times")

    with pytest.raises(OcrError) as error:
        run_ocr(tmp_path, handler)
    assert error.value.kind == ERROR_KIND_RATE_LIMIT


def test_server_error_is_retried_once_then_succeeds(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500) if len(calls) == 1 else httpx.Response(200, json=ocr_reply("Second try"))

    assert run_ocr(tmp_path, handler) == "Second try"
    assert len(calls) == 2


def test_timeouts_give_a_network_error_after_retrying(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(OcrError, match="too long") as error:
        run_ocr(tmp_path, handler)
    assert error.value.kind == ERROR_KIND_NETWORK
    assert len(calls) == config.OCR_MAX_ATTEMPTS


def test_permanent_problems_are_not_retried(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"IsErroredOnProcessing": True, "ErrorMessage": "The API key is invalid"})

    with pytest.raises(OcrError):
        run_ocr(tmp_path, handler)
    assert len(calls) == 1


def test_unreadable_json_is_reported(tmp_path):
    with pytest.raises(OcrError, match="unreadable"):
        run_ocr(tmp_path, lambda request: httpx.Response(200, text="<html>oops</html>"))
