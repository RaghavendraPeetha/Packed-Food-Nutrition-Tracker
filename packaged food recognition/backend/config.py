from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    VLM_BASE_URL: str = "http://localhost:8222/v1"
    VLM_MODEL_NAME: str = ""
    VLM_API_KEY: str = "EMPTY"
    VLM_TIMEOUT: int = 180

    MIN_CONFIDENCE: float = 0.6
    MIN_IMAGE_DIMENSION: int = 160
    MIN_BRIGHTNESS: float = 20.0
    MIN_BLUR_SCORE: float = 60.0
    MAX_UPLOAD_MB: int = 10

    ALLOWED_ORIGINS: str = "http://localhost:8501"
    LOG_LEVEL: str = "INFO"

    @field_validator("VLM_BASE_URL")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("VLM_BASE_URL must start with http:// or https://")
        return value.rstrip("/")

    @field_validator("VLM_MODEL_NAME")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError(
                "VLM_MODEL_NAME is required. Set it in .env "
                "(the model id served by your vLLM server)."
            )
        return value.strip()

    @field_validator("VLM_TIMEOUT")
    @classmethod
    def validate_timeout(cls, value: int) -> int:
        if value < 10:
            raise ValueError("VLM_TIMEOUT must be at least 10 seconds")
        return value

    @field_validator("MIN_CONFIDENCE")
    @classmethod
    def validate_confidence(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("MIN_CONFIDENCE must be between 0 and 1")
        return value

    @field_validator("MAX_UPLOAD_MB")
    @classmethod
    def validate_upload(cls, value: int) -> int:
        if value < 1 or value > 50:
            raise ValueError("MAX_UPLOAD_MB must be between 1 and 50")
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.ALLOWED_ORIGINS.split(",")
            if origin.strip()
        ]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()