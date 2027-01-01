import pytest

from app.core.config import ConfigurationError, Settings, load_settings
from tests.conftest import DB_PASSWORD, HEALTH_TOKEN


def test_reads_environment_variables(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:realpass@localhost/db")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("HEALTH_TOKEN", HEALTH_TOKEN)
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")

    settings = load_settings(_env_file=None)

    assert settings.cors_origins == ["https://a.example", "https://b.example"]
    assert settings.is_production, "an unset ENVIRONMENT must mean production"


def test_missing_required_settings_are_named():
    with pytest.raises(ConfigurationError) as error:
        load_settings(_env_file=None)
    for name in ("DATABASE_URL", "REDIS_URL", "HEALTH_TOKEN"):
        assert name in str(error.value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("environment", "staging"),
        ("log_level", "LOUD"),
        ("database_url", "sqlite:///x.db"),
        ("database_url", "postgresql://u:p@localhost/db"),
        ("database_url", "postgresql+psycopg://u:p@localhost"),
        ("database_url", "postgresql+psycopg://u:p@localhost:port/db"),
        ("database_url", "nonsense"),
        ("redis_url", "http://localhost"),
        ("redis_url", "redis://"),
        ("redis_url", "redis://localhost:99999/0"),
        ("health_token", "short"),
        ("health_token", "change-me" * 5),
        ("cors_origins", "*"),
        ("cors_origins", "https://*.example.com"),
        ("cors_origins", "https://example.com/"),
        ("cors_origins", "https://example.com/path"),
        ("cors_origins", "https://user@example.com"),
        ("cors_origins", "example.com"),
        ("max_request_body_bytes", 0),
        ("request_timeout_seconds", 0),
        ("db_pool_size", 0),
    ],
)
def test_rejects_invalid_values(make_settings, name, value):
    with pytest.raises(ConfigurationError, match=name.upper()):
        make_settings(**{name: value})


def test_production_requires_real_password_and_https(make_settings):
    make_settings(environment="production")
    for url in ("postgresql+psycopg://u:change-me@h/db", "postgresql+psycopg://u@h/db"):
        with pytest.raises(ConfigurationError, match="real password"):
            make_settings(environment="production", database_url=url)
    with pytest.raises(ConfigurationError, match="https"):
        make_settings(environment="production", cors_origins="http://localhost:3000")


def test_secrets_are_not_exposed(make_settings):
    secret = "TOPSECRETVALUE"
    with pytest.raises(ConfigurationError) as error:
        make_settings(health_token=secret, database_url=f"mysql://u:{secret}@h/db")
    assert secret not in str(error.value)
    assert error.value.__cause__ is None and error.value.__context__ is None

    text = repr(make_settings())
    assert DB_PASSWORD not in text and HEALTH_TOKEN not in text


def test_env_example_lists_every_setting():
    from app.core.config import ENV_FILE

    example = ENV_FILE.with_name(".env.example").read_text(encoding="utf-8")
    for name in Settings.model_fields:
        assert f"{name.upper()}=" in example


R2 = {
    "storage_provider": "r2",
    "r2_endpoint_url": "https://account.r2.cloudflarestorage.com",
    "r2_bucket": "bucket",
    "r2_access_key_id": "r2-key-sentinel",
    "r2_secret_access_key": "r2-secret-sentinel",
}


def test_r2_requires_every_credential(make_settings):
    assert "sentinel" not in repr(make_settings(**R2))
    for name in list(R2)[1:]:
        with pytest.raises(ConfigurationError, match=name.upper()):
            make_settings(**R2 | {name: None})
    with pytest.raises(ConfigurationError, match="https"):
        make_settings(**R2 | {"r2_endpoint_url": "http://account.example"})


@pytest.mark.parametrize("ending", ["/bucket", "/", "?x=1"])
def test_r2_address_must_not_name_the_bucket(make_settings, ending):
    with pytest.raises(ConfigurationError, match="must not contain a path"):
        make_settings(**R2 | {"r2_endpoint_url": R2["r2_endpoint_url"] + ending})


def test_forgotten_provider_is_noticed_in_production(make_settings):
    forgotten = R2 | {"storage_provider": "local"}
    assert make_settings(**forgotten).storage_provider == "local"
    with pytest.raises(ConfigurationError, match="STORAGE_PROVIDER is not r2") as error:
        make_settings(**forgotten, environment="production")
    assert "sentinel" not in str(error.value)
    make_settings(environment="production")
    make_settings(**R2, environment="production")


def test_storage_cannot_be_inside_the_website(make_settings):
    for path in ("../public/uploads", "../out", "../public"):
        for name in ("local_storage_dir", "work_dir"):
            with pytest.raises(ConfigurationError, match="website"):
                make_settings(**{name: path})
    assert make_settings().local_storage_dir.is_absolute()


def test_maximum_lifetime_covers_the_retention(make_settings):
    with pytest.raises(ConfigurationError, match="FILE_MAX_LIFETIME_SECONDS"):
        make_settings(file_retention_seconds=7200, file_max_lifetime_seconds=7199)
    make_settings(file_retention_seconds=7200, file_max_lifetime_seconds=7200)


def test_upload_allowance_has_room_for_the_largest_file(make_settings):
    with pytest.raises(ConfigurationError, match="UPLOAD_BYTES_PER_HOUR"):
        make_settings(upload_bytes_per_hour=26_214_400)
