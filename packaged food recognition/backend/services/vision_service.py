import io
from typing import Any, Optional

from PIL import Image

from backend.config import settings
from backend.models.schemas import BASIS_CHOICES, NUTRIENT_FIELDS
from backend.services import llm

FIELD_LABELS = {
    "product_name": "product name",
    "net_quantity": "package weight/volume",
    "basis": "nutrition basis (per serving / per 100 g / per 100 ml)",
    "serving_size": "serving size",
    "serving_unit": "serving size unit",
    "pieces_per_serving": "pieces per serving",
    "energy_kcal": "calories",
    "energy_kj": "energy (kJ)",
    "protein_g": "protein",
    "carbohydrate_g": "carbohydrates",
    "sugar_g": "sugar",
    "added_sugar_g": "added sugars",
    "sugar_alcohol_g": "sugar alcohols",
    "fat_g": "fat",
    "saturated_fat_g": "saturated fat",
    "trans_fat_g": "trans fat",
    "monounsaturated_fat_g": "monounsaturated fat",
    "polyunsaturated_fat_g": "polyunsaturated fat",
    "fiber_g": "fiber",
    "cholesterol_mg": "cholesterol",
    "sodium_mg": "sodium",
    "potassium_mg": "potassium",
    "calcium_mg": "calcium",
    "iron_mg": "iron",
    "vitamin_a_mcg": "vitamin A",
    "vitamin_c_mg": "vitamin C",
    "vitamin_d_mcg": "vitamin D",
}

ISSUE_MESSAGES = {
    "no_nutrition_label": (
        "This photo doesn't show a nutrition table - it looks like the front of the package. "
        "Please photograph the side or back of the package where the nutrition facts are printed, "
        "close-up and well-lit."
    ),
    "nutrition_label_unreadable": (
        "The nutrition information in this photo is not clear enough to read. "
        "Please retake the photo closer to the nutrition table, with good lighting and no glare."
    ),
    "partial_nutrition_label": (
        "I can see the nutrition table, but some important values are missing or unreadable: {fields}. "
        "Please retake the photo so the entire nutrition table is in frame and readable."
    ),
    "low_confidence": (
        "I couldn't read this label reliably. "
        "Please retake the photo closer to the nutrition table with good lighting."
    ),
}

GENERIC_MESSAGE = (
    "I couldn't read the nutrition information from this photo. "
    "Please take a clear, close photo of the nutrition label with good lighting and no glare."
)

NUMBER_FIELDS = (
    "net_quantity",
    "serving_size",
    "pieces_per_serving",
    *tuple(NUTRIENT_FIELDS),
)

_SCHEMA_LINES = "\n".join(
    f'  "{field}": number or null,' for field in NUMBER_FIELDS
)

SYSTEM_PROMPT = """You are an expert nutrition-label reader.

RULES (never violate these):
1. Never infer or guess nutrition values that are unreadable. If any number is blurry, obstructed, cropped, ambiguous, or uncertain, set that field to null and list it in "missing_fields".
2. Set "retry_required": true when the serving size, nutrition basis, package quantity, or any required nutrient value cannot be reliably determined.
3. Set "nutrition_label_visible": false if the photo does not contain a nutrition table at all.
4. Do not calculate or estimate any nutrient from uncertain values. Report exactly what you can read.
5. "net_quantity" is the total package weight/volume printed on the pack (e.g. 120 g, 500 ml, 6 pieces).
6. Always pick exactly one "issue_type" from: "no_nutrition_label", "nutrition_label_unreadable", "partial_nutrition_label", or null when the label was read successfully.
   - "no_nutrition_label": no nutrition table visible in the photo (e.g. front of package, ingredients list, random object).
   - "nutrition_label_unreadable": a nutrition table is visible but is blurred, dark, glary, cropped, or otherwise unreadable.
   - "partial_nutrition_label": the table is readable but important fields (serving size, basis, calories, package quantity) are missing or unreadable.
7. Do not write essays or instructions in "reason". Keep it to one short phrase (max 10 words) or null."""

PROMPT = f"""Look at the image and extract the nutrition information from the food package label.

Return STRICT JSON only, with exactly this structure:

{{
  "product_name": "string or null",
  "net_quantity_unit": "g", "ml", "kg", "l", "pieces" or null,
  "basis": "per_serving" | "per_100g" | "per_100ml" | "per_piece" | "per_package" or null,
  "serving_unit": "g", "ml", "pieces" or null,
{_SCHEMA_LINES}
  "additional_nutrients": [{{"name": "vitamin b12", "value": 0.5, "unit": "mcg"}}, ...] or null,
  "nutrition_label_visible": true or false,
  "nutrition_label_readable": true or false,
  "retry_required": true or false,
  "issue_type": "no_nutrition_label" | "nutrition_label_unreadable" | "partial_nutrition_label" | null,
  "missing_fields": ["field names as strings"],
  "reason": "one short phrase or null",
  "confidence": number between 0 and 1
}}

Notes:
- "basis" means how the nutrients are reported: per serving, per 100 g, per 100 ml, per piece, or per package.
- If nutrients are reported per 100 g but the serving size is also printed, use basis "per_100g" and fill serving_size/serving_unit as extra info.
- Extract EVERY value printed on the label, including added sugars, sugar alcohols, trans fat, cholesterol, potassium, calcium, iron, and vitamins (A, C, D) when present. Put null only for values NOT printed on the label or not readable.
- "additional_nutrients" captures ANY other nutrient printed on the label that is not a fixed field above (e.g. vitamin B12, zinc, magnesium, selenium, niacin, folate, vitamin E, vitamin K, iodine, phosphorus, fluoride). For each entry: "name" is the nutrient name as printed (lowercased), "value" the number, "unit" the printed unit (g, mg, mcg, IU, %, ...). Set it to null when there are no other nutrients.
- Vitamin/mineral units: vitamin A in mcg, vitamin D in mcg, vitamin C/calcium/iron/potassium in mg. If the label uses IU, keep the number and report unit "IU".
- If a value is on the label but blurred/cropped, put null and add its field name to "missing_fields".
- Set "retry_required": true whenever "serving_size" or "basis" cannot be read reliably, or when the numbers needed for calculation are not readable, or when confidence is low.
- If the photo is not a nutrition label at all, set nutrition_label_visible=false, retry_required=true, issue_type="no_nutrition_label"."""


def _translate_fields(fields: list[str]) -> list[str]:
    translated = []
    for field in fields:
        label = FIELD_LABELS.get(str(field), str(field).replace("_", " "))
        if label not in translated:
            translated.append(label)
    return translated


def _clamp_non_negative(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return max(0.0, value)


UNIT_ALIASES = {
    "grams": "g", "gram": "g", "gm": "g", "gms": "g", "gr": "g",
    "milligrams": "mg", "milligram": "mg",
    "micrograms": "mcg", "microgram": "mcg",
    "µg": "mcg", "μg": "mcg", "ug": "mcg",
    "millilitres": "ml", "milliliters": "ml",
    "milliliter": "ml", "millilitre": "ml",
    "litres": "l", "liters": "l", "liter": "l", "litre": "l",
    "kilojoules": "kj", "kilojoule": "kj",
    "calories": "kcal", "calorie": "kcal",
}


def _parse_additional_nutrients(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        return []
    parsed: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        unit = str(item.get("unit") or "").strip().lower()
        value = llm.to_float(item.get("value"))
        if not name or value is None or not unit:
            continue
        parsed.append(
            {
                "name": name[:50],
                "value": _clamp_non_negative(value),
                "unit": UNIT_ALIASES.get(unit, unit)[:10],
            }
        )
    return parsed


def _friendly_message(issue_type: Optional[str], missing_fields: list[str]) -> str:
    template = ISSUE_MESSAGES.get(issue_type or "")
    if template is None:
        return GENERIC_MESSAGE
    if issue_type == "partial_nutrition_label" and missing_fields:
        fields = ", ".join(_translate_fields(missing_fields)[:5])
        return template.format(fields=fields)
    return template


def _needs_closer_shot(image_bytes: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            width, height = img.size
        return min(width, height) < 600
    except Exception:
        return False


def analyze_label(image_bytes: bytes) -> dict[str, Any]:
    data = llm.chat_json(PROMPT, image_bytes=image_bytes, system=SYSTEM_PROMPT)
    if data is None:
        return {
            "retry_required": True,
            "message": GENERIC_MESSAGE,
            "missing_fields": [],
            "product": None,
            "nutrition": None,
        }

    confidence = llm.to_float(data.get("confidence")) or 0.0
    retry_required = bool(data.get("retry_required", False))
    label_visible = bool(data.get("nutrition_label_visible", True))
    label_readable = bool(data.get("nutrition_label_readable", True))
    missing_fields = data.get("missing_fields") or []

    basis = str(data.get("basis") or "").strip().lower()
    if basis not in BASIS_CHOICES:
        basis = None
        if "basis" not in missing_fields:
            missing_fields.append("basis")

    if not label_visible:
        return {
            "retry_required": True,
            "message": _friendly_message("no_nutrition_label", missing_fields),
            "missing_fields": [],
            "product": None,
            "nutrition": None,
        }

    if retry_required or not label_readable:
        issue_type = data.get("issue_type")
        if issue_type not in ISSUE_MESSAGES:
            issue_type = "nutrition_label_unreadable"
        message = _friendly_message(issue_type, missing_fields)
        if issue_type == "nutrition_label_unreadable" and _needs_closer_shot(image_bytes):
            message += (
                " The nutrition table looks small in the photo - "
                "move closer and fill the frame with the table, then retake."
            )
        return {
            "retry_required": True,
            "message": message,
            "missing_fields": (
                missing_fields if issue_type == "partial_nutrition_label" else []
            ),
            "product": None,
            "nutrition": None,
        }

    if confidence < settings.MIN_CONFIDENCE:
        return {
            "retry_required": True,
            "message": _friendly_message("low_confidence", missing_fields),
            "missing_fields": [],
            "product": None,
            "nutrition": None,
        }

    product = {
        "name": data.get("product_name"),
        "net_quantity": _clamp_non_negative(llm.to_float(data.get("net_quantity"))),
        "net_quantity_unit": data.get("net_quantity_unit"),
    }

    nutrition: dict[str, Any] = {
        "product_name": data.get("product_name"),
        "net_quantity_unit": data.get("net_quantity_unit"),
        "basis": basis,
        "serving_unit": data.get("serving_unit"),
        "additional_nutrients": _parse_additional_nutrients(
            data.get("additional_nutrients")
        ),
    }
    nutrition.update(
        {
            field: _clamp_non_negative(llm.to_float(data.get(field)))
            for field in NUMBER_FIELDS
        }
    )
    nutrition["confidence"] = min(1.0, max(0.0, confidence))

    if nutrition["basis"] is None or (
        nutrition["basis"] == "per_serving" and nutrition["serving_size"] is None
    ):
        return {
            "retry_required": True,
            "message": _friendly_message("partial_nutrition_label", missing_fields),
            "missing_fields": _translate_fields(missing_fields)[:5],
            "product": None,
            "nutrition": None,
        }

    return {
        "retry_required": False,
        "message": "Nutrition information recognized.",
        "missing_fields": missing_fields,
        "product": product,
        "nutrition": nutrition,
    }