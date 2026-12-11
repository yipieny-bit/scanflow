# ScanFlow — image prête à héberger (l'app mobile installable pointe sur ce serveur)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SCANFLOW_STORE=/tmp/scanflow_store \
    PORT=8000

# libs nécessaires à OpenCV / Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY core ./core
COPY static ./static

EXPOSE 8000

# un seul worker : le registre des téléchargements est en mémoire
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT} --workers 1"]
