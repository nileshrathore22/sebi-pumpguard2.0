from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./pumpguard.db"
    redis_url: str = "redis://localhost:6379/0"
    admin_api_key: str = "change-me"
    model_seed: int = 42
    min_history: int = 60
    model_embargo: int = 21
    alert_rate_budget: float = 0.01
    data_start: str = "2018-01-01"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"


settings = Settings()
