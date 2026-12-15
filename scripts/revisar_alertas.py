"""Revisión autónoma de alertas (workflow alertas.yml)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.vigilancia import revisar_alertas

if __name__ == "__main__":
    enviados = revisar_alertas(enviar="--sin-enviar" not in sys.argv,
                               forzar="--forzar" in sys.argv)
    print(f"Eventos avisados: {len(enviados)}")
