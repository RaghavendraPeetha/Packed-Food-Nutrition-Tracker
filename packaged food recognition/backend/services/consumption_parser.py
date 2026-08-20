from typing import Optional

from backend.models.schemas import KIND_CHOICES, Consumption
from backend.services import llm

SYSTEM_PROMPT = """You convert a user's sentence about how much packaged food they consumed into a structured JSON. Understand the user's intent. Never refuse on unknown words - if the user names a unit you have not seen before, still parse it.

"kind" is the category of the amount. Choose exactly one:
- "piece": counted items the user ate (3 biscuits, 2 cookies, half a biscuit, 5 slices, one bar from a box)
- "weight": a mass amount (50 g, 0.1 kg, 30 grams, 200 mg)
- "volume": a liquid amount (250 ml, 0.5 l, half a litre)
- "serving": servings or portions (2 servings, half a serving)
- "container": a fraction or count of the WHOLE package/container (half the chocolate, quarter of the packet, the whole bottle, 1 full pack, half the box)
- "other": anything else that cannot be converted from a label (2 bites, one scoop, a handful, 3 spoonfuls, 1 glass, 1 cup)

Rules:
- "quantity" is the number (e.g. 3, 2.5, 250). "fraction" is a decimal for half/quarter/three-quarters/full (0.5, 0.25, 0.75, 1.0). Set quantity to null when fraction is set, and vice versa.
- "unit" is the unit word the user used, lowercased (biscuit, bite, chocolate, packet, g, ml, serving, bar). For weight use "g", "kg" or "mg"; for volume use "ml" or "l".
- "grams_per_unit" is an optional weight per single unit the user mentions (e.g. "each bite is about 3 grams", "each biscuit is 5 g", "one piece weighs around 10 grams"). If the user gives such information, capture it as a number.
- "package_quantity" and "package_unit" capture the TOTAL package size when the user mentions it (e.g. "the 250 ml bottle", "half of the total 500 ml packet", "the 120 g pack"). This is separate from what was consumed.
- "half the chocolate" is kind "container" (the chocolate is the package). "half a chocolate" is a piece of one chocolate -> kind "piece".
- Do NOT write explanations in "note". If you truly cannot understand the amount, set quantity, unit, fraction, kind, grams_per_unit and package_quantity to null and explain in "note" what you need clarified.

Examples:
- "I ate 3 biscuits" -> {"quantity": 3, "unit": "biscuit", "fraction": null, "kind": "piece", "note": null}
- "half the packet" -> {"quantity": null, "unit": "packet", "fraction": 0.5, "kind": "container", "note": null}
- "half the chocolate" -> {"quantity": null, "unit": "chocolate", "fraction": 0.5, "kind": "container", "note": null}
- "half a biscuit" -> {"quantity": null, "unit": "biscuit", "fraction": 0.5, "kind": "piece", "note": null}
- "I drank half the bottle" -> {"quantity": null, "unit": "bottle", "fraction": 0.5, "kind": "container", "note": null}
- "i drank half of the total 250 ml bottle" -> {"quantity": null, "unit": "bottle", "fraction": 0.5, "kind": "container", "package_quantity": 250, "package_unit": "ml", "note": null}
- "half the 120 g packet" -> {"quantity": null, "unit": "packet", "fraction": 0.5, "kind": "container", "package_quantity": 120, "package_unit": "g", "note": null}
- "250 ml" -> {"quantity": 250, "unit": "ml", "fraction": null, "kind": "volume", "note": null}
- "I ate half the packet of chips" -> {"quantity": null, "unit": "packet", "fraction": 0.5, "kind": "container", "note": null}
- "2 servings" -> {"quantity": 2, "unit": "serving", "fraction": null, "kind": "serving", "note": null}
- "2 bites of the chocolate, each bite about 3 grams" -> {"quantity": 2, "unit": "bite", "fraction": null, "kind": "other", "grams_per_unit": 3, "note": null}
- "3 biscuits, each biscuit is around 5 g" -> {"quantity": 3, "unit": "biscuit", "fraction": null, "kind": "piece", "grams_per_unit": 5, "note": null}
- "one scoop of ice cream" -> {"quantity": 1, "unit": "scoop", "fraction": null, "kind": "other", "note": null}
- "a handful" -> {"quantity": 1, "unit": "handful", "fraction": null, "kind": "other", "note": null}

Return STRICT JSON: {"quantity": number or null, "unit": string or null, "fraction": number or null, "kind": "piece"|"weight"|"volume"|"serving"|"container"|"other"|null, "grams_per_unit": number or null, "package_quantity": number or null, "package_unit": string or null, "note": string or null}"""

PROMPT = """Parse this user statement into JSON:
"{}"

Return exactly:
{{"quantity": number or null, "unit": string or null, "fraction": number or null, "kind": "piece"|"weight"|"volume"|"serving"|"container"|"other"|null, "grams_per_unit": number or null, "package_quantity": number or null, "package_unit": string or null, "note": string or null}}"""


def parse_consumption(text: str) -> Consumption:
    raw = (text or "").strip()
    if not raw:
        return Consumption(
            raw_text=raw,
            note="Please tell me how much you consumed.",
        )
    data: Optional[dict] = llm.chat_json(PROMPT.format(raw), system=SYSTEM_PROMPT)
    if data is None:
        return Consumption(
            raw_text=raw,
            note="I could not understand how much you consumed. Try something like '3 biscuits', 'half the packet', or '250 ml'.",
        )
    kind = data.get("kind")
    if kind not in KIND_CHOICES:
        kind = None
    return Consumption(
        raw_text=raw,
        quantity=llm.to_float(data.get("quantity")),
        unit=data.get("unit"),
        fraction=llm.to_float(data.get("fraction")),
        kind=kind,
        grams_per_unit=llm.to_float(data.get("grams_per_unit")),
        package_quantity=llm.to_float(data.get("package_quantity")),
        package_unit=data.get("package_unit"),
        note=data.get("note"),
    )