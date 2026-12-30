import pytest

from app.config import Config

SECURE = {
    "username": "api-user",
    "password": "a-long-api-password",
    "mail_username": "smtp-user",
    "mail_password": "a-long-smtp-password",
}


@pytest.mark.parametrize("variable", ["ENV", "ENVIRONMENT"])
def test_environment_is_read_from_env_and_environment(monkeypatch, variable):
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setenv(variable, "production")

    assert Config().environment == "production"


def test_environment_takes_precedence_over_env(monkeypatch):
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setenv("ENVIRONMENT", "production")

    assert Config().environment == "production"


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("barua-pepe-user", "barua-pepe-password"),
        ("<USERNAME>", "<PASSWORD>"),
        ("", ""),
        ("api-user", "barua-pepe-password"),
    ],
)
def test_production_rejects_default_api_credentials(username, password):
    config = Config(
        environment="production",
        **{**SECURE, "username": username, "password": password},
    )

    with pytest.raises(RuntimeError, match="USERNAME and PASSWORD"):
        config.validate_production_settings()


def test_production_accepts_changed_credentials():
    Config(environment="production", **SECURE).validate_production_settings()


def test_development_does_not_validate_credentials():
    Config(environment="development").validate_production_settings()
