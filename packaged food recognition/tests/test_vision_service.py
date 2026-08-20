from backend.services import vision_service


class TestFriendlyMessages:
    def test_no_nutrition_label(self):
        message = vision_service._friendly_message("no_nutrition_label", [])
        assert "front of the package" in message

    def test_unreadable(self):
        message = vision_service._friendly_message("nutrition_label_unreadable", [])
        assert "not clear enough" in message

    def test_partial_lists_fields(self):
        message = vision_service._friendly_message(
            "partial_nutrition_label", ["serving_size", "basis"]
        )
        assert "serving size" in message
        assert "nutrition basis" in message

    def test_partial_caps_field_count(self):
        message = vision_service._friendly_message(
            "partial_nutrition_label",
            ["serving_size", "energy_kcal", "protein_g", "fat_g", "sugar_g",
             "zebra_field_x", "yeti_field_y"],
        )
        assert "serving size" in message
        assert "zebra field x" not in message

    def test_unknown_type_falls_back(self):
        message = vision_service._friendly_message("bogus_type", [])
        assert message == vision_service.GENERIC_MESSAGE


class TestFieldTranslation:
    def test_known_field(self):
        assert vision_service._translate_fields(["energy_kcal"]) == ["calories"]

    def test_unknown_field_snake_cased(self):
        assert vision_service._translate_fields(["mystery_nutrient"]) == [
            "mystery nutrient"
        ]

    def test_known_expanded_field(self):
        assert vision_service._translate_fields(["added_sugar_g"]) == ["added sugars"]

    def test_deduplicates(self):
        translated = vision_service._translate_fields(["sugar_g", "sugar_g"])
        assert translated == ["sugar"]


class TestClamp:
    def test_negative_clamped(self):
        assert vision_service._clamp_non_negative(-5.0) == 0.0

    def test_positive_kept(self):
        assert vision_service._clamp_non_negative(95.0) == 95.0

    def test_none_kept(self):
        assert vision_service._clamp_non_negative(None) is None


class TestAdditionalNutrientsParsing:
    def test_parses_valid_entries(self):
        parsed = vision_service._parse_additional_nutrients(
            [
                {"name": "Vitamin B12", "value": 0.5, "unit": "mcg"},
                {"name": "Zinc", "value": "8 mg", "unit": "mg"},
                {"name": "Magnesium", "value": 100, "unit": "Milligrams"},
            ]
        )
        assert parsed == [
            {"name": "Vitamin B12", "value": 0.5, "unit": "mcg"},
            {"name": "Zinc", "value": 8.0, "unit": "mg"},
            {"name": "Magnesium", "value": 100.0, "unit": "mg"},
        ]

    def test_drops_invalid_entries(self):
        parsed = vision_service._parse_additional_nutrients(
            [
                {"name": "", "value": 1, "unit": "g"},
                {"name": "Junk", "value": "abc", "unit": "g"},
                {"name": "Junk2", "value": 5, "unit": ""},
                "not a dict",
            ]
        )
        assert parsed == []

    def test_non_list_returns_empty(self):
        assert vision_service._parse_additional_nutrients(None) == []
        assert vision_service._parse_additional_nutrients({"name": "x"}) == []

    def test_negative_value_clamped(self):
        parsed = vision_service._parse_additional_nutrients(
            [{"name": "Odd", "value": -3, "unit": "g"}]
        )
        assert parsed == [{"name": "Odd", "value": 0.0, "unit": "g"}]

    def test_unit_aliases_normalized(self):
        parsed = vision_service._parse_additional_nutrients(
            [{"name": "Niacin", "value": 2, "unit": "µg"}]
        )
        assert parsed[0]["unit"] == "mcg"