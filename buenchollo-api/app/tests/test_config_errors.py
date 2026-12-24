"""Arranque con un `.env` mal puesto o con variables antiguas."""
import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_un_error_de_configuracion_no_imprime_los_valores():
    secret = "987654321:valor-inventado"
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None, app_env="production", cors_origins="*", telegram_bot_token=secret)
    assert "CORS_ORIGINS" in str(info.value)
    assert "valor-inventado" not in str(info.value)


def test_un_env_con_los_ajustes_retirados_de_amazon_arranca(tmp_path, monkeypatch):
    lines = {
        "AMAZON_MARKETPLACE": "www.amazon.es",
        "AMAZON_AUTH_ENDPOINT": "https://api.amazon.co.uk/auth/o2/token",
        "AMAZON_OAUTH_SCOPE": "creatorsapi::default",
        "AMAZON_SUPPORTED_CREDENTIAL_VERSIONS": '["3.2","3.1","3.3"]',
    }
    env = tmp_path / ".env"
    env.write_text("\n".join(f"{k}={v}" for k, v in lines.items()) + "\nAPP_NAME=desde-env\n", encoding="utf-8")
    # En Docker llegan por `env_file` como variables de entorno, no solo por el archivo.
    for key, value in lines.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=env)
    assert settings.app_name == "desde-env"
    assert not hasattr(settings, "amazon_marketplace")
