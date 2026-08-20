import logging

from fastapi import APIRouter, File, UploadFile

from backend.config import settings
from backend.models.schemas import (
    AnalyzeLabelResponse,
    CalculateRequest,
    CalculateResponse,
)
from backend.services import image_quality, nutrient_calculator, vision_service
from backend.services.consumption_parser import parse_consumption
from backend.services.llm import VLMError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["nutrition"])

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}


def _upload_error(message: str) -> AnalyzeLabelResponse:
    return AnalyzeLabelResponse(
        status="error",
        retry_required=True,
        message=message,
    )


@router.post("/analyze-label", response_model=AnalyzeLabelResponse)
async def analyze_label(image: UploadFile = File(...)) -> AnalyzeLabelResponse:
    if image.content_type and image.content_type not in ALLOWED_CONTENT_TYPES:
        return _upload_error(
            "Please upload a JPG, PNG or WEBP image."
        )

    data = await image.read()
    if not data:
        return _upload_error("The uploaded image is empty. Please try again.")

    if len(data) > settings.max_upload_bytes:
        return _upload_error(
            f"The image is too large (max {settings.MAX_UPLOAD_MB} MB). "
            "Please upload a smaller photo."
        )

    basic = image_quality.check_image_basic(data)
    if not basic["ok"]:
        logger.info(
            "Image rejected by quality checks: %s", basic["issues"]
        )
        return AnalyzeLabelResponse(
            status="retry",
            retry_required=True,
            message=" ".join(basic["issues"]),
        )

    try:
        result = vision_service.analyze_label(data)
    except VLMError as exc:
        logger.error("Vision model failure: %s", exc)
        return _upload_error(str(exc))
    except Exception:
        logger.exception("Unexpected error during label analysis")
        return _upload_error(
            "Something went wrong while reading the label. Please try again."
        )

    if result["retry_required"]:
        return AnalyzeLabelResponse(
            status="retry",
            retry_required=True,
            message=result["message"],
            missing_fields=result["missing_fields"],
        )

    logger.info(
        "Label recognized: %s (basis=%s, confidence=%.2f)",
        result["product"].get("name") if result["product"] else "unknown",
        result["nutrition"]["basis"],
        result["nutrition"]["confidence"],
    )
    return AnalyzeLabelResponse(
        status="success",
        retry_required=False,
        message=result["message"],
        missing_fields=result["missing_fields"],
        product=result["product"],
        nutrition=result["nutrition"],
    )


@router.post("/calculate", response_model=CalculateResponse)
async def calculate(payload: CalculateRequest) -> CalculateResponse:
    try:
        consumption = parse_consumption(payload.consumption_text)
    except VLMError as exc:
        logger.error("Language model failure: %s", exc)
        return CalculateResponse(status="error", message=str(exc))
    except Exception:
        logger.exception("Unexpected error during consumption parsing")
        return CalculateResponse(
            status="error",
            message="Something went wrong while understanding your consumption. Please try again.",
        )

    if (
        consumption.quantity is None
        and consumption.fraction is None
        and consumption.unit is None
        and consumption.kind is None
    ):
        return CalculateResponse(
            status="error",
            message=consumption.note
            or "I couldn't understand how much you consumed. Try '3 biscuits', 'half packet', or '250 ml'.",
            interpreted_consumption=consumption,
        )

    resolution = nutrient_calculator.resolve_consumption(
        payload.nutrition, consumption
    )

    if resolution.status == "need_information":
        return CalculateResponse(
            status="need_information",
            message=resolution.question,
            interpreted_consumption=consumption,
            resolution=resolution,
        )

    consumed = nutrient_calculator.calculate_nutrients(
        payload.nutrition, resolution
    )
    consumed_additional = nutrient_calculator.calculate_additional_nutrients(
        payload.nutrition, resolution
    )

    if not consumed and not consumed_additional:
        return CalculateResponse(
            status="error",
            message="No nutrient values were recognized on the label, so nothing could be calculated.",
            interpreted_consumption=consumption,
            resolution=resolution,
        )

    logger.info(
        "Calculated consumption for %r: %s (+%d additional nutrients)",
        payload.consumption_text,
        consumed,
        len(consumed_additional),
    )
    return CalculateResponse(
        status="ok",
        interpreted_consumption=consumption,
        resolution=resolution,
        consumed_nutrients=consumed,
        consumed_additional_nutrients=consumed_additional,
    )