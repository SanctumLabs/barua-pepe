"""
Configurations for application. These are global variables that the app will use in its entire
lifetime
"""
from functools import lru_cache
from typing import Optional, AnyStr
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from dotenv import load_dotenv

load_dotenv()


def load_from_file(path: str, mode: str, encoding: str) -> AnyStr:
    """
    Convenience function that reads contents of a file
    @param path file path
    @param mode file mode to use when opening file
    @param encoding file encoding
    @returns contents of the file
    """
    with open(file=path, mode=mode, encoding=encoding) as file:
        return file.read()


# pylint: disable=too-few-public-methods
class Config(BaseSettings):
    """
    Application settings

    You can overwrite any of these settings by having an environment
    variable with the uppercased version of the name
    """

    server_name: str = "Barua Pepe"
    description: str = "Simple RESTful Email Server"
    base_url: str = "/api/v1/baruapepe"
    # read from ENVIRONMENT when set (the original name), otherwise from ENV (the variable
    # documented in .env.example and used by the logger and asgi_server.py)
    environment: str = Field(
        default="development", validation_alias=AliasChoices("environment", "env")
    )
    docs_disabled: bool = False

    # smtp settings
    mail_smtp_enabled: bool = True
    mail_server: str = "localhost"
    mail_port: int = 1025
    mail_use_tls: bool = False
    mail_use_ssl: bool = False
    mail_username: str = "baruapepe"
    mail_password: str = "password"
    # seconds to wait on SMTP connect and each SMTP command; keep below the Celery soft time limit
    mail_timeout: float = 30

    # validity applied when a request has no expires_at: OTPs (category "otp") and others
    default_expiry_seconds: int = 24 * 60 * 60
    otp_expiry_seconds: int = 5 * 60

    # mail api settings
    mail_api_token: str = ""
    mail_api_url: str = ""

    result_backend: Optional[str] = "rpc://"

    # sentry settings
    sentry_dsn: str = ""
    sentry_enabled: bool = False
    sentry_traces_sample_rate: float = 0.5
    sentry_debug_enabled: bool = False

    # security settings
    username: str = "barua-pepe-user"
    password: str = "barua-pepe-password"

    model_config = SettingsConfigDict(populate_by_name=True)

    def validate_production_settings(self):
        """Validate critical configuration that must be set when running in production.

        Raises a RuntimeError when required production settings are missing or left as insecure defaults.
        This is intentionally only enforced when environment == 'production' so local development is unaffected.
        """
        if self.environment != "production":
            return

        errors = []
        insecure_api_credentials = ("", "barua-pepe-user", "barua-pepe-password",
                                    "<USERNAME>", "<PASSWORD>")
        if self.username in insecure_api_credentials or self.password in insecure_api_credentials:
            errors.append("USERNAME and PASSWORD for the API must be changed from their defaults")
        # If SMTP is enabled, ensure credentials were changed from defaults
        if self.mail_smtp_enabled:
            default_username = self.mail_username in (
                "baruapepe",
                "barua-pepe",
                "barua-pepe-user",
            )
            default_password = self.mail_password in (
                "password",
                "barua-pepe-password",
            )
            if default_username or default_password:
                errors.append("SMTP credentials appear to be default/insecure")
        else:
            # If SMTP disabled, require a mail API token
            if not self.mail_api_token:
                errors.append("MAIL_API_TOKEN must be set when SMTP is disabled in production")

        if errors:
            raise RuntimeError("Invalid production configuration: " + "; ".join(errors))


config = Config()


@lru_cache()
def get_config():
    """
    Gets configuration This is wrapped with lru_cache to ensure we don't continuously read from .env file on restarts
    """
    return Config()
