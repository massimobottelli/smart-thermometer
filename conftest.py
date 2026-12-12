"""Configurazione pytest: rende il pacchetto `app` importabile dai test."""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Evita che l'import di app.api carichi la configurazione locale di produzione
# durante i test: le API di test iniettano config/DB tramite create_app().
os.environ.setdefault(
    "SMART_THERMOMETER_CONFIG",
    "/nonexistent/smart-thermometer-test-config.yaml",
)

