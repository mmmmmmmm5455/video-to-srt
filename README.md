# 🎬 video-to-srt

> Speech-to-text subtitle pipeline — 影片語音自動轉字幕 Pipeline

Transcribe videos to SRT subtitles offline. Supports **faster-whisper**, **whisper.cpp**, **ONNX Runtime**, Web UI, REST API, vector search, translation, and Docker deployment.

離線將影片語音轉為 SRT 字幕。支援多種轉錄後端、Web UI、REST API、向量搜尋、翻譯、Docker 部署。

---

## Features / 功能

| Feature | CLI | Web UI | API |
|---------|-----|--------|-----|
| Transcribe / 轉錄 | ✅ `transcribe.py` | ✅ | ✅ `POST /transcribe` |
| Batch / 批次 | ✅ `transcribe.py ./dir` | — | — |
| Watch / 監控 | ✅ `watch_transcribe.py` | — | — |
| Proofread / 校對 | ✅ `--proof` | ✅ | — |
| Vector Search / 向量搜尋 | ✅ `subtitle_search.py` | ✅ auto-index | ✅ `GET /search` |
| Translate / 翻譯 | ✅ `translate.py` | — | ✅ `POST /translate` |
| Quantize / 量化 | ✅ `quantize_model.py` | — | — |

### Backends / 後端

| Backend | Speed | Accuracy | Setup |
|---------|-------|----------|-------|
| **faster-whisper** (default) | ⚡ Fast | ★★★★ | `pip install faster-whisper` |
| **whisper.cpp** | ⚡ Very fast | ★★★ | Build from source |
| **ONNX Runtime** | ⚡ Fast | ★★★★ | `pip install optimum[onnxruntime]` |

### Performance / 效能 (19s English, CPU i5-1335U)

| Backend | Model | RTF | WER | Memory |
|---------|-------|-----|-----|--------|
| faster-whisper | tiny | 1.56x | 42% | ~50MB |
| faster-whisper | base | **0.48x** | 37% | ~99MB |
| faster-whisper | small | 0.84x | **32%** | ~300MB |
| whisper.cpp | base | 1.09x | — | ~150MB |

---

## Quick Start / 快速開始

```bash
# Single file / 單檔轉換
python transcribe.py video.mp4

# Batch directory / 批次處理
python transcribe.py ./videos/

# Mixed language / 混合語言
python transcribe.py video.mkv --lang auto

# With proofreading / 自動校對
python transcribe.py video.mp4 --proof
```

### Web UI

```bash
python web_ui.py
# → http://localhost:7860
```

### REST API

```bash
pip install fastapi uvicorn
python api.py
# → http://localhost:8000/docs
```

### Docker

```bash
docker build -t video-to-srt .
docker run -p 7860:7860 video-to-srt

# With GPU
docker build -t video-to-srt:cuda -f Dockerfile.cuda .
docker run --gpus all -p 7860:7860 video-to-srt:cuda

# Full stack
docker compose up -d
```

---

## Installation / 安裝

### Requirements / 需求

- **Python 3.10+**
- **ffmpeg** (for audio extraction)
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Linux: `apt-get install ffmpeg`

### Python Dependencies / Python 依賴

```bash
# Core (required)
pip install faster-whisper

# Optional features
pip install sentence-transformers chromadb     # Vector search
pip install watchdog                            # Watch mode
pip install gradio                               # Web UI
pip install fastapi uvicorn                      # REST API
pip install optimum[onnxruntime]                 # ONNX backend
```

---

## CLI Reference / 命令列參考

### Transcribe / 轉錄

```bash
python transcribe.py <input> [options]

Arguments:
  input                     Video file, directory, or glob pattern

Options:
  --model {tiny,base,small,medium,large-v3}
                            Model size (default: base)
  --lang LANG               Language code (zh/en/ja/ko/auto, default: zh)
  --output-dir DIR          Output directory (default: ./output)
  --proof                   Auto-proofread subtitles
  --whisper-cpp [PATH]      Use whisper.cpp backend
  --onnx                    Use ONNX Runtime backend
  --parallel                Parallel mode for long videos
  --chunk-mins N            Chunk duration in minutes (default: 10)
```

### Translate / 翻譯

```bash
export LLM_API_KEY=sk-...
python translate.py input.srt --target-lang zh --bilingual
python translate.py input.srt --target-lang en --provider anthropic

Options:
  --target-lang LANG         Target language (default: zh)
  --source-lang LANG         Source language (empty = auto)
  --bilingual                Output bilingual subtitles
  --provider {openai,anthropic}
  --batch-size N             Blocks per batch (default: 10)
```

### Vector Search / 向量搜尋

```bash
# Index SRT files
python subtitle_search.py index *.srt

# Search
python subtitle_search.py search "查詢關鍵字"

# List indexed
python subtitle_search.py list
```

### Quantize / 量化模型

```bash
python quantize_model.py --model base --types q5_0 q8_0
python quantize_model.py --model small --all
```

### Watch / 監控模式

```bash
python watch_transcribe.py ./watch_dir --model base --proof
```

---

## API Documentation / API 文檔

Start server: `python api.py` → http://localhost:8000/docs

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| POST | `/transcribe` | Upload video → SRT |
| POST | `/translate` | Translate SRT |
| GET | `/search` | Chroma vector search |

### Example: Transcribe

```bash
curl -X POST http://localhost:8000/transcribe \
  -F "file=@video.mp4" \
  -F "model=base" \
  -F "lang=en"
```

### Example: Search

```bash
curl "http://localhost:8000/search?query=elephant&top_k=3"
```

---

## Project Structure / 專案結構

```
video-to-srt/
├── transcribe.py              # Core transcription pipeline
├── proofread.py               # Subtitle proofreading
├── watch_transcribe.py        # Directory watcher
├── subtitle_search.py         # Chroma vector search
├── web_ui.py                  # Gradio Web UI
├── translate.py               # LLM subtitle translation
├── quantize_model.py          # Whisper model quantization
├── api.py                     # FastAPI REST API
├── Dockerfile                 # CPU Docker build
├── Dockerfile.cuda            # GPU (CUDA) Docker build
├── docker-compose.yml         # Full stack deployment
├── deploy.sh                  # Build & push script
├── mypy.ini                   # Type checker config
├── .dockerignore
├── .github/workflows/verify.yml   # CI
├── tests/
│   ├── run_verification.py    # Benchmark & verification
│   └── test_e2e.py            # End-to-end tests
└── docs/
    ├── FINAL_REPORT.md
    └── FINAL_EVALUATION.md
```

---

## Architecture / 架構

```
Video Input → ffmpeg (16kHz WAV) → Whisper Model → Segments → SRT/JSON
                                      │
                    ┌─────────────────┼─────────────────┐
                    │                 │                 │
              faster-whisper    whisper.cpp      ONNX Runtime
              (CTranslate2)     (C++ ggml)      (optimum)

Post-processing:
  Segments → Merge Short → Split Long → Proofread → SRT

Storage:
  SRT → Chroma DB (vector embeddings) → Semantic Search

Interfaces:
  CLI → Gradio Web UI → FastAPI REST API
```

---

## Development / 開發

```bash
# Install all dev dependencies
pip install mypy pytest

# Type checking
mypy --config-file mypy.ini

# Run tests
python tests/test_e2e.py

# Run verification
python tests/run_verification.py
```

### CI

GitHub Actions workflow runs on push/PR:
- **lint**: Python syntax check on Ubuntu
- **verify**: Import tests + SRT round-trip + edge case tests on Windows

---

## License / 授權

MIT

## Author

Built with [Claude Code](https://claude.ai/code) — Anthropic
