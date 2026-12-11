#!/usr/bin/env bash
# ScanFlow — démarrage en une commande.
#   ./run.sh                 → http://localhost:8000
#   PORT=9000 ./run.sh       → autre port
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
HOST="${HOST:-0.0.0.0}"
VENV=".venv"

if [ ! -d "$VENV" ]; then
  echo "▸ Création de l'environnement virtuel…"
  python3 -m venv --system-site-packages "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

needs_install() {
  python - <<'PY'
import importlib.util, sys
required = ["fastapi", "uvicorn", "multipart", "pymupdf", "reportlab",
            "pptx", "docx", "cv2", "PIL", "numpy", "pdf2docx",
            "rapidocr_onnxruntime"]
missing = [m for m in required if importlib.util.find_spec(m) is None]
if missing:
    print("▸ Modules manquants : " + ", ".join(missing))
    sys.exit(0)
sys.exit(1)
PY
}

if needs_install; then
  echo "▸ Installation des dépendances (une seule fois)…"
  pip install --upgrade pip -q
  if ! pip install -q -r requirements.txt; then
    echo "▸ Nouvelle tentative sans opencv-python-headless…"
    pip install -q fastapi "uvicorn[standard]" python-multipart PyMuPDF reportlab \
      python-docx python-pptx pdf2docx pillow numpy rapidocr-onnxruntime
  fi
fi

python -c "import cv2" 2>/dev/null || pip install -q opencv-python-headless

echo "▸ ScanFlow démarre sur http://localhost:${PORT}"
exec python -m uvicorn app:app --host "$HOST" --port "$PORT"
