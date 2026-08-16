FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
COPY hash_ledger.py .
COPY auth.py .
COPY storage.py .
COPY features.py .
COPY model/ ./model/
EXPOSE 8080
# Render (and most PaaS hosts) inject a PORT env var the container must bind
# to — shell form (not JSON array form) is required so ${PORT} expands.
# Falls back to 8080 for local `docker run` where PORT isn't set.
# --workers 1: safe default for a 512MB free-tier instance. Each worker
# loads its own copy of scikit-learn/XGBoost (~150-250MB) — 4 workers on
# a 512MB box will OOM. Raise this only on a paid tier with more RAM.
CMD sh -c "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"
