from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

BASIS_CHOICES = ("per_serving", "per_100g", "per_100ml", "per_piece", "per_package")
KIND_CHOICES = ("piece", "weight", "volume", "serving", "container", "other")
NUTRIENT_FIELDS: dict[str, str] = {
    "energy_kcal": "kcal",
    "energy_kj": "kJ",
    "protein_g": "g",
    "carbohydrate_g": "g",
    "sugar_g": "g",
    "added_sugar_g": "g",
    "sugar_alcohol_g": "g",
    "fat_g": "g",
    "saturated_fat_g": "g",
    "trans_fat_g": "g",
    "monounsaturated_fat_g": "g",
    "polyunsaturated_fat_g": "g",
    "fiber_g": "g",
    "cholesterol_mg": "mg",
    "sodium_mg": "mg",
    "potassium_mg": "mg",
    "calcium_mg": "mg",
    "iron_mg": "mg",
    "vitamin_a_mcg": "mcg",
    "vitamin_c_mg": "mg",
    "vitamin_d_mcg": "mcg",
}


class AdditionalNutrient(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    value: float = Field(ge=0)
    unit: str = Field(min_length=1, max_length=10)


class NutritionLabel(BaseModel):
    product_name: Optional[str] = None
    net_quantity: Optional[float] = Field(default=None, ge=0)
    net_quantity_unit: Optional[str] = None
    basis: Optional[str] = None
    serving_size: Optional[float] = Field(default=None, ge=0)
    serving_unit: Optional[str] = None
    pieces_per_serving: Optional[float] = Field(default=None, ge=0)
    energy_kcal: Optional[float] = Field(default=None, ge=0)
    energy_kj: Optional[float] = Field(default=None, ge=0)
    protein_g: Optional[float] = Field(default=None, ge=0)
    carbohydrate_g: Optional[float] = Field(default=None, ge=0)
    sugar_g: Optional[float] = Field(default=None, ge=0)
    added_sugar_g: Optional[float] = Field(default=None, ge=0)
    sugar_alcohol_g: Optional[float] = Field(default=None, ge=0)
    fat_g: Optional[float] = Field(default=None, ge=0)
    saturated_fat_g: Optional[float] = Field(default=None, ge=0)
    trans_fat_g: Optional[float] = Field(default=None, ge=0)
    monounsaturated_fat_g: Optional[float] = Field(default=None, ge=0)
    polyunsaturated_fat_g: Optional[float] = Field(default=None, ge=0)
    fiber_g: Optional[float] = Field(default=None, ge=0)
    cholesterol_mg: Optional[float] = Field(default=None, ge=0)
    sodium_mg: Optional[float] = Field(default=None, ge=0)
    potassium_mg: Optional[float] = Field(default=None, ge=0)
    calcium_mg: Optional[float] = Field(default=None, ge=0)
    iron_mg: Optional[float] = Field(default=None, ge=0)
    vitamin_a_mcg: Optional[float] = Field(default=None, ge=0)
    vitamin_c_mg: Optional[float] = Field(default=None, ge=0)
    vitamin_d_mcg: Optional[float] = Field(default=None, ge=0)
    additional_nutrients: list[AdditionalNutrient] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)

    @field_validator("basis")
    @classmethod
    def validate_basis(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in BASIS_CHOICES:
            raise ValueError(f"basis must be one of {BASIS_CHOICES}")
        return value


class AnalyzeLabelResponse(BaseModel):
    status: str = "retry"
    retry_required: bool = True
    message: Optional[str] = None
    missing_fields: list[str] = Field(default_factory=list)
    product: Optional[dict[str, Any]] = None
    nutrition: Optional[NutritionLabel] = None


class Consumption(BaseModel):
    raw_text: str
    quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = None
    fraction: Optional[float] = Field(default=None, gt=0, le=1)
    kind: Optional[str] = None
    grams_per_unit: Optional[float] = Field(default=None, ge=0)
    package_quantity: Optional[float] = Field(default=None, ge=0)
    package_unit: Optional[str] = None
    note: Optional[str] = None


class CalculateRequest(BaseModel):
    nutrition: NutritionLabel
    consumption_text: str = Field(min_length=1)


class ResolutionResult(BaseModel):
    status: str = "ok"
    multiplier: Optional[float] = Field(default=None, ge=0)
    servings_consumed: Optional[float] = Field(default=None, ge=0)
    consumed_amount: Optional[float] = Field(default=None, ge=0)
    consumed_amount_unit: Optional[str] = None
    steps: list[str] = Field(default_factory=list)
    question: Optional[str] = None


class CalculateResponse(BaseModel):
    status: str = "ok"
    interpreted_consumption: Optional[Consumption] = None
    resolution: Optional[ResolutionResult] = None
    consumed_nutrients: Optional[dict[str, float]] = None
    consumed_additional_nutrients: Optional[list[AdditionalNutrient]] = None
    message: Optional[str] = None