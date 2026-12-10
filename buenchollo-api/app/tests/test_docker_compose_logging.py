"""Ningún contenedor usa el driver de logs por defecto del NAS (incidente del
2026-12-10: el driver «db» de Synology dejó de leer y colgó el scheduler)."""
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parents[2] / "docker-compose.yml"


def test_todos_los_servicios_usan_json_file_con_rotacion():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    for name, service in services.items():
        logging = service.get("logging")
        assert logging, f"{name} sin `logging`"
        assert logging["driver"] == "json-file", name
        assert logging["options"] == {"max-size": "10m", "max-file": "3"}, name
