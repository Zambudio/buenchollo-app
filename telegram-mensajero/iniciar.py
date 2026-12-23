"""Arranque del mensajero. Lo ejecuta el acceso directo, sobre una copia temporal."""

import sys
from pathlib import Path

# Con `python -I` la carpeta del programa no está en la ruta de búsqueda.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mensajero.assistant import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
