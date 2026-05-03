from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from run import app, main


def test_run_main_uses_settings_for_uvicorn() -> None:
    fake_settings = SimpleNamespace(app_host="127.0.0.1", app_port=9000)
    with patch("run.get_settings", return_value=fake_settings), patch("run.uvicorn.run") as mock_run:
        main()
    mock_run.assert_called_once_with(
        app,
        host="127.0.0.1",
        port=9000,
        reload=False,
    )
