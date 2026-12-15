# Build from the repo root:  docker build -f backend/Dockerfile .
# (the image needs samples/ for demo mode and evals/results/ for the /evals page)
FROM python:3.12-slim

# Tesseract is used for OCR on scanned pages (milestone 3).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

COPY backend/ .
COPY samples/ /samples/
COPY evals/results/ /evals/results/
ENV SAMPLES_DIR=/samples EVALS_RESULTS_DIR=/evals/results
# Tesseract's multithreading thrashes on small shared CPUs (Render free = 0.1 CPU) and was
# twice as slow there. One thread is faster on any server this runs on.
ENV OMP_THREAD_LIMIT=1

EXPOSE 8000
# Apply migrations, then serve. Render/Fly set $PORT; locally it defaults to 8000.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
