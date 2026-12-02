from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    vk_workspace_bot_token: str = ""
    vk_workspace_api_url: str = "https://myteam.mail.ru/bot/v1"

    alertmanager_allowed_channel_ids: str = ""
    nxs_backup_channel_id: str = ""
    zabbix_channel_id: str = ""

    alertmanager_webhook_secret: str = ""
    nxs_backup_webhook_secret: str = ""
    zabbix_webhook_secret: str = ""

    nxs_message_key: str = "message"
    zabbix_message_field: str = "message"
    zabbix_subject_field: str = "subject"

    max_request_bytes: int = 1_048_576
    max_message_chars: int = 4000


@lru_cache
def get_settings() -> Settings:
    return Settings()
