from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração lida de variáveis de ambiente com prefixo WEBHOOK_."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="WEBHOOK_", extra="ignore")

    database_url: str = "sqlite:///./webhooks.db"
    # Origem -> lista de segredos. Mais de um segredo permite trocar a chave sem downtime.
    secrets: dict[str, list[SecretStr]] = Field(min_length=1)
    admin_token: SecretStr = Field(min_length=32)
    timestamp_tolerance_seconds: int = Field(default=300, ge=30, le=3600)
    max_body_bytes: int = Field(default=256 * 1024, ge=1024, le=5 * 1024 * 1024)
    enable_docs: bool = True

    @field_validator("secrets")
    @classmethod
    def secrets_must_be_strong(
        cls, value: dict[str, list[SecretStr]]
    ) -> dict[str, list[SecretStr]]:
        for source, keys in value.items():
            if not keys or any(len(k.get_secret_value()) < 32 for k in keys):
                raise ValueError(f"A origem '{source}' precisa de segredos com 32+ caracteres.")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
