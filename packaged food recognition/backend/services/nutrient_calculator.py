from typing import Optional

from backend.models.schemas import (
    AdditionalNutrient,
    KIND_CHOICES,
    NUTRIENT_FIELDS,
    Consumption,
    NutritionLabel,
    ResolutionResult,
)

BASIS_LABELS = {
    "per_serving": "per serving",
    "per_100g": "per 100 g",
    "per_100ml": "per 100 ml",
    "per_piece": "per piece",
    "per_package": "per package",
}

WEIGHT_WORDS = {
    "g", "gram", "grams", "gm", "kg", "kilo", "kilos", "kilogram",
    "kilograms", "mg", "milligram", "milligrams",
}

VOLUME_WORDS = {
    "ml", "milliliter", "milliliters", "millilitre", "millilitres",
    "cc", "l", "litre", "litres", "liter", "liters",
}

PIECE_WORDS = {
    "piece", "pieces", "biscuit", "biscuits", "cookie", "cookies",
    "cracker", "crackers", "wafer", "wafers", "slice", "slices",
    "chip", "chips", "bar", "bars",
}

SERVING_WORDS = {"serving", "servings", "portion", "portions"}

CONTAINER_WORDS = {
    "packet", "packets", "pack", "packs", "package", "pouch", "sachet",
    "box", "boxes", "bottle", "bottles", "can", "cans", "chocolate",
    "bag", "bags", "container", "carton", "tin", "jar", "tub",
}


def _need(question: str, steps: list[str]) -> ResolutionResult:
    return ResolutionResult(
        status="need_information",
        steps=steps,
        question=question,
    )


def _ok(
    multiplier: float,
    steps: list[str],
    servings_consumed: Optional[float] = None,
    consumed_amount: Optional[float] = None,
    consumed_amount_unit: Optional[str] = None,
) -> ResolutionResult:
    return ResolutionResult(
        status="ok",
        multiplier=multiplier,
        servings_consumed=servings_consumed,
        consumed_amount=consumed_amount,
        consumed_amount_unit=consumed_amount_unit,
        steps=steps,
    )


def _amount_value(consumption: Consumption) -> Optional[float]:
    return consumption.fraction if consumption.fraction is not None else consumption.quantity


def _to_grams(consumption: Consumption) -> Optional[float]:
    qty = consumption.quantity
    if qty is None:
        return None
    unit = (consumption.unit or "").strip().lower()
    if unit in ("kg", "kilo", "kilos", "kilogram", "kilograms"):
        return qty * 1000
    if unit in ("mg", "milligram", "milligrams"):
        return qty / 1000
    return qty


def _to_ml(consumption: Consumption) -> Optional[float]:
    qty = consumption.quantity
    if qty is None:
        return None
    unit = (consumption.unit or "").strip().lower()
    if unit in ("l", "litre", "litres", "liter", "liters"):
        return qty * 1000
    return qty


def _classify_kind(consumption: Consumption) -> str:
    if consumption.kind in KIND_CHOICES:
        return consumption.kind
    unit = (consumption.unit or "").strip().lower()
    if unit in PIECE_WORDS:
        return "piece"
    if unit in WEIGHT_WORDS:
        return "weight"
    if unit in VOLUME_WORDS:
        return "volume"
    if unit in SERVING_WORDS:
        return "serving"
    if unit in CONTAINER_WORDS:
        return "container"
    return "other"


def _resolve_grams(
    grams: float,
    nutrition: NutritionLabel,
    basis: str,
    net_qty: Optional[float],
    net_unit: str,
    serving_size: Optional[float],
    serving_unit: str,
    pps: Optional[float],
    steps: list[str],
    basis_label: str,
) -> ResolutionResult:
    steps.append(f"You consumed {grams:g} g.")
    if basis == "per_100g":
        mult = grams / 100.0
    elif basis == "per_serving":
        if serving_size is None:
            return _need(
                "The label gives nutrition per serving, but the serving size is not readable. Do you know the serving size in grams?",
                steps,
            )
        if serving_unit not in ("", "g"):
            return _need(
                f"The serving size is {serving_size:g} {serving_unit}, but you consumed grams. Do you know the serving size in grams?",
                steps,
            )
        mult = grams / serving_size
    elif basis == "per_package":
        if net_qty is None or net_unit != "g":
            return _need(
                "The label gives nutrition per package, but the package weight is not readable. Do you know the total package weight?",
                steps,
            )
        mult = grams / net_qty
    elif basis == "per_piece":
        if serving_size is not None and pps is not None and serving_unit in ("", "g"):
            weight_per_piece = serving_size / pps
            mult = grams / weight_per_piece
            pieces = grams / weight_per_piece
            steps.append(f"At ~{weight_per_piece:g} g per piece, that's ~{pieces:g} piece{'s' if pieces != 1 else ''}.")
        else:
            return _need(
                "The label gives nutrition per piece, but I can't determine the weight of one piece. Do you know how many grams one piece weighs?",
                steps,
            )
    else:
        return _need(
            f"The label gives nutrition {basis_label}, but you entered grams. Can you tell me the amount in the package's unit instead?",
            steps,
        )
    servings = None
    if basis == "per_serving":
        servings = mult
    elif serving_size is not None and serving_unit in ("", "g"):
        servings = grams / serving_size
    return _ok(mult, steps, servings, grams, "g")


def resolve_consumption(
    nutrition: NutritionLabel, consumption: Consumption
) -> ResolutionResult:
    steps: list[str] = []
    basis = nutrition.basis
    net_qty = nutrition.net_quantity
    net_unit = (nutrition.net_quantity_unit or "").strip().lower()
    serving_size = nutrition.serving_size
    serving_unit = (nutrition.serving_unit or "").strip().lower()
    pps = nutrition.pieces_per_serving
    kind = _classify_kind(consumption)
    amount = _amount_value(consumption)

    if amount is None:
        return _need(
            "I couldn't understand the amount you consumed. Please describe it like '3 biscuits', 'half the packet', 'half the bottle', or '250 ml'.",
            steps,
        )

    basis_label = BASIS_LABELS.get(basis, basis or "unknown")
    steps.append(f"Nutrition values are reported {basis_label}.")

    serving_text = "unknown"
    if serving_size is not None:
        serving_text = f"{serving_size:g} {serving_unit}" if serving_unit else f"{serving_size:g}"
    if pps is not None:
        serving_text += f" ({pps:g} piece{'s' if pps != 1 else ''})"
    if serving_size is not None or pps is not None:
        steps.append(f"Serving size: {serving_text}.")

    # Helper: user said "2 bites, each ~3 grams" -> total grams available.
    grams_from_units: Optional[float] = None
    if (
        consumption.grams_per_unit is not None
        and consumption.quantity is not None
    ):
        grams_from_units = consumption.quantity * consumption.grams_per_unit

    def _use_grams_from_units() -> ResolutionResult:
        steps.append(
            f"At ~{consumption.grams_per_unit:g} g each, "
            f"{consumption.quantity:g} {consumption.unit or 'unit'}{'s' if consumption.quantity != 1 else ''} "
            f"= {grams_from_units:g} g."
        )
        return _resolve_grams(
            grams_from_units, nutrition, basis, net_qty, net_unit,
            serving_size, serving_unit, pps, steps, basis_label,
        )

    # ================= PIECES =================
    if kind == "piece":
        pieces = amount
        steps.append(f"You consumed {pieces:g} piece{'s' if pieces != 1 else ''}.")
        if basis == "per_piece":
            return _ok(pieces, steps, None, pieces, "piece")
        if basis == "per_serving":
            if pps is None:
                if grams_from_units is not None:
                    return _use_grams_from_units()
                return _need(
                    "The label gives nutrition per serving, but I can't tell how many pieces make one serving. Do you know how many pieces are in one serving?",
                    steps,
                )
            mult = pieces / pps
            steps.append(f"{pieces:g} piece{'s' if pieces != 1 else ''} = {mult:g} serving{'s' if mult != 1 else ''}.")
            return _ok(mult, steps, mult, pieces, "piece")
        if grams_from_units is not None:
            return _use_grams_from_units()
        return _need(
            f"The label gives nutrition {basis_label}. To convert {pieces:g} piece{'s' if pieces != 1 else ''}, I need the weight of one piece or how the package reports pieces. Do you know either?",
            steps,
        )

    # ================= WEIGHT =================
    if kind == "weight":
        grams = _to_grams(consumption)
        if grams is None:
            return _need("How many grams did you consume?", steps)
        return _resolve_grams(
            grams, nutrition, basis, net_qty, net_unit,
            serving_size, serving_unit, pps, steps, basis_label,
        )

    # ================= VOLUME =================
    if kind == "volume":
        ml = _to_ml(consumption)
        if ml is None:
            return _need("How many millilitres did you consume?", steps)
        steps.append(f"You consumed {ml:g} ml.")
        if basis == "per_100ml":
            mult = ml / 100.0
        elif basis == "per_serving":
            if serving_size is None:
                return _need(
                    "The label gives nutrition per serving, but the serving size is not readable. Do you know the serving size in ml?",
                    steps,
                )
            if serving_unit not in ("", "ml"):
                return _need(
                    f"The serving size is {serving_size:g} {serving_unit}, but you consumed ml. Do you know the serving size in ml?",
                    steps,
                )
            mult = ml / serving_size
        elif basis == "per_package":
            if net_qty is None or net_unit != "ml":
                return _need(
                    "The label gives nutrition per package, but the package volume is not readable. Do you know the total volume?",
                    steps,
                )
            mult = ml / net_qty
        else:
            return _need(
                f"The label gives nutrition {basis_label}, but you entered ml. Can you tell me the amount in pieces instead?",
                steps,
            )
        servings = None
        if basis == "per_serving":
            servings = mult
        elif serving_size is not None and serving_unit in ("", "ml"):
            servings = ml / serving_size
        return _ok(mult, steps, servings, ml, "ml")

    # ================= SERVINGS =================
    if kind == "serving":
        servings = amount
        steps.append(f"You consumed {servings:g} serving{'s' if servings != 1 else ''}.")
        if basis == "per_serving":
            return _ok(servings, steps, servings, servings, "serving")
        if basis in ("per_100g", "per_100ml"):
            if serving_size is None:
                return _need(
                    "The label gives nutrition per 100 g/ml, but the serving size is not readable. Do you know the serving size?",
                    steps,
                )
            consumed = servings * serving_size
            mult = consumed / 100.0
            steps.append(f"{servings:g} serving{'s' if servings != 1 else ''} = {consumed:g} {serving_unit or 'units'}.")
        elif basis == "per_piece":
            if pps is None:
                return _need(
                    "The label gives nutrition per piece, but I can't tell how many pieces are in one serving. Do you know?",
                    steps,
                )
            mult = servings * pps
            steps.append(f"{servings:g} serving{'s' if servings != 1 else ''} = {mult:g} piece{'s' if mult != 1 else ''}.")
        elif basis == "per_package":
            if net_qty is None or serving_size is None or serving_unit != net_unit:
                return _need(
                    "The label gives nutrition per package. I need servings per package to convert your amount. Do you know how many servings are in the package?",
                    steps,
                )
            servings_per_package = net_qty / serving_size
            mult = servings / servings_per_package
            steps.append(
                f"The package holds {servings_per_package:g} servings, so {servings:g} serving{'s' if servings != 1 else ''} = {mult:g} package{'s' if mult != 1 else ''}."
            )
        else:
            return _need(
                f"The label gives nutrition {basis_label}, so I can't directly convert servings. Can you tell me the amount in pieces or grams instead?",
                steps,
            )
        return _ok(mult, steps, servings, servings, "serving")

    # ================= CONTAINER (packet / bottle / bar / chocolate / ...) =================
    if kind == "container":
        units = amount
        container_name = (consumption.unit or "package").strip().lower()
        steps.append(f"You consumed {units:g} {container_name}{'s' if units != 1 else ''}.")
        pkg_qty = net_qty
        pkg_unit = net_unit
        if pkg_qty is None and consumption.package_quantity is not None:
            pkg_qty = consumption.package_quantity
            pkg_unit = (consumption.package_unit or "").strip().lower()
            steps.append(
                f"You said the {container_name} holds {pkg_qty:g} {pkg_unit}."
            )
        if pkg_qty is None:
            return _need(
                f"The package quantity is not readable. Do you know the total net weight/volume of the {container_name} (e.g. 120 g, 500 ml)?",
                steps,
            )
        consumed = units * pkg_qty
        steps.append(f"That's {consumed:g} {pkg_unit or 'units'} of the package.")
        if basis == "per_100g" and pkg_unit == "g":
            mult = consumed / 100.0
        elif basis == "per_100ml" and pkg_unit == "ml":
            mult = consumed / 100.0
        elif basis == "per_package":
            mult = units
        elif basis == "per_serving":
            if serving_size is None:
                return _need(
                    "The label gives nutrition per serving, but the serving size is not readable. Do you know the serving size?",
                    steps,
                )
            if serving_unit not in ("", pkg_unit):
                return _need(
                    f"The serving size is {serving_size:g} {serving_unit} but the package is {pkg_qty:g} {pkg_unit}. What is the serving size in {pkg_unit}?",
                    steps,
                )
            mult = consumed / serving_size
            steps.append(
                f"{consumed:g} {pkg_unit} = {mult:g} serving{'s' if mult != 1 else ''}."
            )
        elif basis == "per_piece":
            if serving_size is None or pps is None or serving_unit not in ("", pkg_unit):
                return _need(
                    "The label gives nutrition per piece, but I can't convert the package fraction. How many pieces are in the package?",
                    steps,
                )
            pieces_in_package = (pkg_qty / serving_size) * pps
            mult = units * pieces_in_package
            steps.append(
                f"~{pieces_in_package:g} pieces per package, so you consumed ~{units * pieces_in_package:g} pieces."
            )
        else:
            return _need(
                f"The label gives nutrition {basis_label}. Can you tell me your amount in {pkg_unit} instead?",
                steps,
            )
        servings = mult if basis == "per_serving" else None
        return _ok(mult, steps, servings, units, container_name)

    # ================= OTHER (bites, scoops, handfuls, cups, ...) =================
    if kind == "other":
        if grams_from_units is not None:
            return _use_grams_from_units()
        unit_word = consumption.unit or "amount"
        return _need(
            f"I understand you consumed {amount:g} {unit_word}{'s' if amount != 1 else ''}. "
            "These units can't be converted reliably from the label alone. "
            "Could you tell me the amount in ml, grams, pieces, or as a fraction of the package (e.g. 'half the packet')?",
            steps,
        )


def calculate_nutrients(
    nutrition: NutritionLabel, resolution: ResolutionResult
) -> dict[str, float]:
    if resolution.multiplier is None:
        return {}
    mult = resolution.multiplier
    consumed: dict[str, float] = {}
    for field, unit in NUTRIENT_FIELDS.items():
        value = getattr(nutrition, field, None)
        if value is None:
            continue
        result = value * mult
        consumed[field] = round(result, 2)
    if "energy_kcal" in consumed:
        consumed["energy_kcal"] = round(consumed["energy_kcal"], 1)
    return consumed


def calculate_additional_nutrients(
    nutrition: NutritionLabel, resolution: ResolutionResult
) -> list[AdditionalNutrient]:
    if resolution.multiplier is None:
        return []
    mult = resolution.multiplier
    return [
        AdditionalNutrient(
            name=item.name,
            value=round(item.value * mult, 2),
            unit=item.unit,
        )
        for item in nutrition.additional_nutrients
    ]