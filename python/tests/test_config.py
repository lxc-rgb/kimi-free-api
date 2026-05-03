from __future__ import annotations

from pathlib import Path

from app import config as config_module
from app.config import CONVERSATION_STATE_FILE, Settings, get_settings


def test_settings_load_env_file(tmp_path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "REFRESH_TOKEN=Bearer env-token\nSERVER_HOST=127.0.0.2\nSERVER_PORT=9001\nKIMI_REFERER=https://www.kimi.com/\nINITIAL_CONVERSATION_ID=seed-conv\nAUTO_CONVERSATION_ENABLED=false\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("REFRESF_TOKEN", raising=False)
    settings = Settings(_env_file=env_path)
    assert settings.default_token == "env-token"
    assert settings.app_host == "127.0.0.2"
    assert settings.app_port == 9001
    assert settings.kimi_referer == "https://www.kimi.com/"
    assert settings.initial_conversation_id == "seed-conv"
    assert settings.auto_conversation_enabled is False


def test_environment_overrides_env_file(tmp_path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("REFRESH_TOKEN=Bearer env-token\nSERVER_HOST=127.0.0.2\n", encoding="utf-8")
    monkeypatch.setenv("REFRESH_TOKEN", "Bearer env-override")
    monkeypatch.setenv("SERVER_HOST", "127.0.0.3")
    settings = Settings(_env_file=env_path)
    assert settings.default_token == "env-override"
    assert settings.app_host == "127.0.0.3"


def test_legacy_token_name_loads_from_env_file(tmp_path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("REFRESF_TOKEN=Bearer legacy-token\n", encoding="utf-8")
    monkeypatch.delenv("REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("REFRESF_TOKEN", raising=False)
    settings = Settings(_env_file=env_path)
    assert settings.default_token == "legacy-token"


def test_default_env_file_path_is_configured() -> None:
    assert Settings.model_config.get("env_file") == config_module.ENV_FILE


def test_get_settings_uses_default_env_file(tmp_path, monkeypatch) -> None:
    env_path = config_module.ENV_FILE
    original_exists = env_path.exists()
    original_content = env_path.read_text(encoding="utf-8") if original_exists else None
    monkeypatch.delenv("REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("REFRESF_TOKEN", raising=False)
    env_path.write_text("REFRESH_TOKEN=Bearer cached-env-token\n", encoding="utf-8")
    get_settings.cache_clear()
    try:
        settings = get_settings()
    finally:
        get_settings.cache_clear()
        if original_exists and original_content is not None:
            env_path.write_text(original_content, encoding="utf-8")
        elif env_path.exists():
            env_path.unlink()
    assert settings.default_token == "cached-env-token"


def test_env_example_exists() -> None:
    assert Path(config_module.ENV_FILE.parent / ".env.example").exists()


def test_conversation_state_file_path() -> None:
    assert CONVERSATION_STATE_FILE.name == ".conversation_state.json"
