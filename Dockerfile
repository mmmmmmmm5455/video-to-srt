# video-to-srt: Containerized Pipeline + Web UI
# Build:   docker build -t video-to-srt .
# Run:     docker run -p 7860:7860 video-to-srt
# With GPU: docker run --gpus all -p 7860:7860 video-to-srt

FROM python:3.11-slim

LABEL org.opencontainers.image.title="video-to-srt"
LABEL org.opencontainers.image.description="Speech-to-text subtitle pipeline with Web UI"
LABEL org.opencontainers.image.version="4.0.0"

# ── System deps ────────────────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# ── Python packages ────────────────────────────────────────────
# faster-whisper pulls its own deps (CTranslate2, etc.)
# sentence-transformers + chromadb for vector search
# gradio for Web UI
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
        faster-whisper \
        sentence-transformers \
        chromadb \
        watchdog \
        gradio \
        fastapi \
        uvicorn[standard]

# ── Copy pipeline ──────────────────────────────────────────────
WORKDIR /app
COPY ./*.py /app/
COPY .github/workflows/verify.yml /app/.github/workflows/verify.yml

# Create output dir
RUN mkdir -p /app/output /app/chroma_db

# ── Ports ──────────────────────────────────────────────────────
EXPOSE 7860  # Gradio Web UI
EXPOSE 8000  # FastAPI (optional)

# ── Default: Web UI ───────────────────────────────────────────
CMD ["python3", "web_ui.py", "--port", "7860"]
