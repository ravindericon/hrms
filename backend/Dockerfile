FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# libgl/glib for OpenCV, build tools in case a wheel is missing
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Bake the face model into the image so restarts don't re-download ~330 MB
ENV FACE_MODEL_DIR=/app/.face_models
RUN python -c "from insightface.app import FaceAnalysis; FaceAnalysis(name='buffalo_l', root='/app/.face_models', providers=['CPUExecutionProvider'])" \
    && rm -f /app/.face_models/models/*.zip

ENV PORT=8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1"]
