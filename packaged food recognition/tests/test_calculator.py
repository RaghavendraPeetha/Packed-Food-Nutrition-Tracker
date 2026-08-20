import pytest

from backend.models.schemas import AdditionalNutrient, Consumption, NutritionLabel
from backend.services.nutrient_calculator import (
    calculate_additional_nutrients,
    calculate_nutrients,
    resolve_consumption,
)

BISCUITS = NutritionLabel(
    product_name="Choc Biscuits",
    net_quantity=120,
    net_quantity_unit="g",
    basis="per_serving",
    serving_size=20,
    serving_unit="g",
    pieces_per_serving=2,
    energy_kcal=95,
    protein_g=1.5,
    carbohydrate_g=13.2,
    sugar_g=5.1,
    fat_g=4.2,
    sodium_mg=70,
)

BOTTLE = NutritionLabel(
    product_name="Juice",
    net_quantity=500,
    net_quantity_unit="ml",
    basis="per_100ml",
    serving_size=200,
    serving_unit="ml",
    energy_kcal=40,
    sugar_g=8,
)

PACKET = NutritionLabel(
    product_name="Chips",
    net_quantity=80,
    net_quantity_unit="g",
    basis="per_100g",
    serving_size=25,
    serving_unit="g",
    energy_kcal=450,
    protein_g=10,
    carbohydrate_g=60,
    sugar_g=8,
    added_sugar_g=5,
    fat_g=20,
    saturated_fat_g=8,
    trans_fat_g=1,
    fiber_g=4,
    cholesterol_mg=30,
    sodium_mg=500,
    potassium_mg=200,
    calcium_mg=40,
    iron_mg=2,
    vitamin_a_mcg=100,
    vitamin_c_mg=6,
    vitamin_d_mcg=2,
)

PER_PIECE = NutritionLabel(
    product_name="Candy",
    net_quantity=6,
    net_quantity_unit="pieces",
    basis="per_piece",
    energy_kcal=50,
)


def _resolve(nutrition, q=None, u=None, f=None):
    return resolve_consumption(
        nutrition, Consumption(raw_text="test", quantity=q, unit=u, fraction=f)
    )


def _consumed(nutrition, q=None, u=None, f=None):
    resolution = _resolve(nutrition, q, u, f)
    assert resolution.status == "ok"
    return calculate_nutrients(nutrition, resolution)


class TestBiscuits:
    def test_three_biscuits(self):
        nutrients = _consumed(BISCUITS, 3, "piece")
        assert nutrients["energy_kcal"] == 142.5
        assert nutrients["protein_g"] == 2.25
        assert nutrients["carbohydrate_g"] == 19.8
        assert nutrients["sodium_mg"] == 105

    def test_half_packet(self):
        nutrients = _consumed(BISCUITS, None, "packet", 0.5)
        assert nutrients["energy_kcal"] == 285.0

    def test_missing_pieces_per_serving_asks(self):
        label = BISCUITS.model_copy(update={"pieces_per_serving": None})
        resolution = _resolve(label, 3, "piece")
        assert resolution.status == "need_information"
        assert "pieces" in resolution.question.lower()


class TestBottle:
    def test_half_bottle(self):
        nutrients = _consumed(BOTTLE, None, "bottle", 0.5)
        assert nutrients["energy_kcal"] == 100.0
        assert nutrients["sugar_g"] == 20.0

    def test_ml_amount(self):
        nutrients = _consumed(BOTTLE, 250, "ml")
        assert nutrients["energy_kcal"] == 100.0

    def test_missing_package_volume_asks(self):
        label = BOTTLE.model_copy(update={"net_quantity": None})
        resolution = _resolve(label, None, "bottle", 0.5)
        assert resolution.status == "need_information"
        assert "net" in resolution.question.lower()


class TestPacket:
    def test_half_packet(self):
        nutrients = _consumed(PACKET, None, "packet", 0.5)
        assert nutrients["energy_kcal"] == 180.0
        assert nutrients["protein_g"] == 4.0
        assert nutrients["fat_g"] == 8.0

    def test_grams(self):
        nutrients = _consumed(PACKET, 40, "g")
        assert nutrients["energy_kcal"] == 180.0

    def test_ambiguous_unit_asks(self):
        resolution = _resolve(PACKET, 1, "cup")
        assert resolution.status == "need_information"


class TestPerPiece:
    def test_three_pieces(self):
        nutrients = _consumed(PER_PIECE, 3, "piece")
        assert nutrients["energy_kcal"] == 150.0

    def test_half_packet_unknown_pieces_asks(self):
        resolution = _resolve(PER_PIECE, None, "packet", 0.5)
        assert resolution.status == "need_information"


class TestUnitNormalization:
    def test_biscuit_alias(self):
        nutrients = _consumed(BISCUITS, 3, "biscuits")
        assert nutrients["energy_kcal"] == 142.5

    def test_kg_conversion(self):
        label = PACKET.model_copy(
            update={"net_quantity": 0.08, "net_quantity_unit": "kg"}
        )
        nutrients = _consumed(label, 0.04, "kg")
        assert nutrients["energy_kcal"] == 180.0

    def test_litres_to_ml(self):
        nutrients = _consumed(BOTTLE, 0.25, "l")
        assert nutrients["energy_kcal"] == 100.0


def test_no_nutrients_returns_empty():
    label = BISCUITS.model_copy(
        update={"energy_kcal": None, "protein_g": None, "carbohydrate_g": None,
                "sugar_g": None, "fat_g": None, "sodium_mg": None}
    )
    resolution = _resolve(label, 3, "piece")
    assert resolution.status == "ok"
    assert calculate_nutrients(label, resolution) == {}


class TestGenericKinds:
    def test_container_kind_half_chocolate(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(raw_text="half the chocolate", unit="chocolate",
                        fraction=0.5, kind="container"),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 0.4
        assert calculate_nutrients(PACKET, resolution)["energy_kcal"] == 180.0

    def test_container_kind_full_packet(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(raw_text="full packet", unit="packet",
                        fraction=1.0, kind="container"),
        )
        assert resolution.multiplier == 0.8

    def test_other_kind_asks(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(raw_text="2 bites", quantity=2, unit="bite", kind="other"),
        )
        assert resolution.status == "need_information"
        assert "bites" in resolution.question

    def test_weight_kind_kg(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(raw_text="0.04 kg", quantity=0.04, unit="kg", kind="weight"),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 0.4

    def test_serving_kind(self):
        resolution = resolve_consumption(
            BOTTLE,
            Consumption(raw_text="half a serving", unit="serving",
                        fraction=0.5, kind="serving"),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 1.0  # 0.5 * 200 ml / 100 ml

    def test_unknown_unit_falls_back_to_other(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(raw_text="2 glugs", quantity=2, unit="glug"),
        )
        assert resolution.status == "need_information"


class TestGramsPerUnit:
    def test_other_kind_with_grams_per_unit(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(
                raw_text="2 bites, each about 3 g",
                quantity=2, unit="bite", kind="other", grams_per_unit=3,
            ),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 0.06  # 6 g / 100 g
        assert calculate_nutrients(PACKET, resolution)["energy_kcal"] == 27.0

    def test_piece_kind_with_grams_per_unit(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(
                raw_text="3 biscuits, each around 5 g",
                quantity=3, unit="biscuit", kind="piece", grams_per_unit=5,
            ),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 0.15  # 15 g / 100 g
        assert calculate_nutrients(PACKET, resolution)["energy_kcal"] == 67.5

    def test_steps_include_conversion(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(
                raw_text="2 bites, each about 3 g",
                quantity=2, unit="bite", kind="other", grams_per_unit=3,
            ),
        )
        text = " ".join(resolution.steps)
        assert "3 g each" in text
        assert "6 g" in text

    def test_no_grams_per_unit_still_asks(self):
        resolution = resolve_consumption(
            PACKET,
            Consumption(
                raw_text="2 bites", quantity=2, unit="bite", kind="other",
            ),
        )
        assert resolution.status == "need_information"


class TestPackageSizeFromText:
    def test_half_250ml_bottle_with_missing_label_qty(self):
        label = BOTTLE.model_copy(update={"net_quantity": None})
        resolution = resolve_consumption(
            label,
            Consumption(
                raw_text="i drank half of the total 250 ml bottle",
                unit="bottle", fraction=0.5, kind="container",
                package_quantity=250, package_unit="ml",
            ),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 1.25  # 125 ml / 100 ml
        assert calculate_nutrients(label, resolution)["energy_kcal"] == 50.0

    def test_half_120g_packet_with_missing_label_qty(self):
        label = PACKET.model_copy(update={"net_quantity": None})
        resolution = resolve_consumption(
            label,
            Consumption(
                raw_text="half the 120 g packet",
                unit="packet", fraction=0.5, kind="container",
                package_quantity=120, package_unit="g",
            ),
        )
        assert resolution.status == "ok"
        assert resolution.multiplier == 0.6  # 60 g / 100 g
        assert calculate_nutrients(label, resolution)["energy_kcal"] == 270.0

    def test_steps_mention_user_provided_package(self):
        label = BOTTLE.model_copy(update={"net_quantity": None})
        resolution = resolve_consumption(
            label,
            Consumption(
                raw_text="half of the total 250 ml bottle",
                unit="bottle", fraction=0.5, kind="container",
                package_quantity=250, package_unit="ml",
            ),
        )
        assert "250 ml" in " ".join(resolution.steps)

    def test_missing_package_everywhere_still_asks(self):
        label = BOTTLE.model_copy(update={"net_quantity": None})
        resolution = resolve_consumption(
            label,
            Consumption(
                raw_text="half the bottle", unit="bottle",
                fraction=0.5, kind="container",
            ),
        )
        assert resolution.status == "need_information"


class TestExpandedNutrients:
    def test_all_new_fields_are_calculated(self):
        nutrients = _consumed(PACKET, 50, "g")
        assert nutrients["energy_kcal"] == 225.0
        assert nutrients["added_sugar_g"] == 2.5
        assert nutrients["trans_fat_g"] == 0.5
        assert nutrients["cholesterol_mg"] == 15.0
        assert nutrients["potassium_mg"] == 100.0
        assert nutrients["calcium_mg"] == 20.0
        assert nutrients["iron_mg"] == 1.0
        assert nutrients["vitamin_a_mcg"] == 50.0
        assert nutrients["vitamin_c_mg"] == 3.0
        assert nutrients["vitamin_d_mcg"] == 1.0

    def test_absent_new_fields_are_omitted(self):
        nutrition = NutritionLabel(
            product_name="Plain",
            basis="per_100g",
            energy_kcal=100,
        )
        nutrients = _consumed(nutrition, 50, "g")
        assert "added_sugar_g" not in nutrients
        assert "cholesterol_mg" not in nutrients
        assert nutrients["energy_kcal"] == 50.0


class TestAdditionalNutrients:
    def test_dynamic_nutrients_scaled_with_consumption(self):
        label = PACKET.model_copy(update={
            "additional_nutrients": [
                AdditionalNutrient(name="vitamin b12", value=2.5, unit="mcg"),
                AdditionalNutrient(name="zinc", value=8.0, unit="mg"),
            ]
        })
        resolution = _resolve(label, 50, "g")
        assert resolution.status == "ok"
        scaled = calculate_additional_nutrients(label, resolution)
        assert scaled == [
            AdditionalNutrient(name="vitamin b12", value=1.25, unit="mcg"),
            AdditionalNutrient(name="zinc", value=4.0, unit="mg"),
        ]

    def test_no_additional_nutrients_returns_empty(self):
        assert calculate_additional_nutrients(PACKET, _resolve(PACKET, 50, "g")) == []

    def test_unresolved_consumption_returns_empty(self):
        label = PACKET.model_copy(update={
            "additional_nutrients": [
                AdditionalNutrient(name="magnesium", value=100.0, unit="mg")
            ]
        })
        resolution = _resolve(label, 2, "cup")
        assert resolution.status == "need_information"
        assert calculate_additional_nutrients(label, resolution) == []