"""Logging setup tests."""

from pathlib import Path

from utils.logging import configure_logging


def _write_logging_config(root: Path) -> None:
    config_dir = root / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "logging.yaml").write_text(
        "version: 1\nlevel: INFO\nfile_name: project.log\nconsole: true\n",
        encoding="utf-8",
    )


def test_configure_logging_writes_once_and_is_idempotent(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    _write_logging_config(root)
    logger = configure_logging(root)
    logger.info("phase 0 log check")
    again = configure_logging(root)
    assert again is logger
    assert len(logger.handlers) == 2
    for handler in logger.handlers:
        handler.flush()
    text = (root / "logs" / "project.log").read_text(encoding="utf-8")
    assert "phase 0 log check" in text
