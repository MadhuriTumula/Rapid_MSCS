"""Console and file logging for the research pipeline.

The log file is created under ``logs/``. Configuring the same destination
again does not add a second handler.
"""

import logging
from pathlib import Path

from utils.config import LoggingConfig, load_logging_config
from utils.paths import find_project_root

LOGGER_NAME = "rapid_grocery"
_CONFIGURED_FOR = "_rapid_grocery_logging_key"


def configure_logging(project_root: Path | None = None) -> logging.Logger:
    """Attach console and file handlers using ``config/logging.yaml``."""
    root = find_project_root() if project_root is None else Path(project_root).resolve()
    settings = load_logging_config(root)
    return _configure(root, settings)


def _configure(project_root: Path, settings: LoggingConfig) -> logging.Logger:
    log_dir = project_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = (log_dir / settings.file_name).resolve()
    if log_path.parent != log_dir.resolve():
        raise OSError(f"Log file must stay inside {log_dir}")
    key = (str(log_path), settings.level, settings.console)
    logger = logging.getLogger(LOGGER_NAME)
    if getattr(logger, _CONFIGURED_FOR, None) == key and logger.handlers:
        return logger
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(settings.level)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    if settings.console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    setattr(logger, _CONFIGURED_FOR, key)
    return logger


def get_logger(project_root: Path | None = None) -> logging.Logger:
    """Return the project logger, configuring it if needed."""
    logger = logging.getLogger(LOGGER_NAME)
    if logger.handlers:
        return logger
    return configure_logging(project_root)
