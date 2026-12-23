"""Lo que protege la sesión en el NAS no puede perderse en un cambio del compose."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = (ROOT / "compose.yml").read_text(encoding="utf-8")
CODE = "\n".join(line for line in COMPOSE.splitlines() if not line.strip().startswith("#"))


def test_no_ports_no_shared_folder_and_no_privileges():
    assert "ports:" not in CODE and "env_file" not in CODE and "build:" not in CODE and "privileged" not in CODE
    assert CODE.count(":/") == 1 and "- sesion:/data" in CODE  # el único volumen
    for line in ("read_only: true", "cap_drop: [ALL]", '"no-new-privileges:true"', "mem_limit: 192m", "driver: json-file"):
        assert line in CODE


def test_the_image_runs_without_privileges_and_copies_only_the_code():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "\nUSER 10001\n" in dockerfile and "COPY ." not in dockerfile
    assert (ROOT / ".dockerignore").read_text(encoding="utf-8").startswith("*\n")
