"""Punto di accesso alla configurazione (modalità di compatibilità).

Il caricamento e la validazione sono implementati dal Configuration Manager
in `app.config` (spec §3, §4). Questo modulo mantiene le firme usate da
`main.py` e `api.py`.
"""

from app.config import (  # noqa: F401
    ENV_VAR,
    ConfigError,
    load_config,
    resolve_config_path,
)

__all__ = ["ENV_VAR", "ConfigError", "load_config", "resolve_config_path"]

