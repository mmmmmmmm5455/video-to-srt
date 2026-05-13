#!/usr/bin/env python3
"""
api.py — FastAPI REST API for video-to-srt Pipeline

Provides programmatic access to transcription, translation, and
Chroma vector search via HTTP endpoints.

Usage:
    # Start server
    python api.py [--port 8000]

    # Interactive docs at http://localhost:8000/docs
    # OpenAPI spec at http://localhost:8000/openapi.json

Endpoints:
    POST /transcribe     Upload video → get SRT/JSON
    POST /translate      Translate SRT content → translated SRT
    GET  /search         Chroma vector search
    GET  /health         Health check
"""

import sys
import os
import json
import tempfile
import time
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, Form, Query, HTTPException
from fastapi.responses import PlainTextResponse, JSONResponse

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from transcribe import (
    extract_audio, transcribe_faster_whisper, merge_short_segments,
    split_long_segments, segments_to_srt, VideoToSrtError,
    _get_model,
)
from translate import parse_srt, blocks_to_srt, translate_srt, build_output_blocks


# ─── App State ─────────────────────────────────────────────────

class AppState:
    def __init__(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="videosrt_api_"))
        self.output_dir = self.temp_dir / "output"
        self.output_dir.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.video = AppState()
    yield
    # Cleanup temp files
    import shutil
    shutil.rmtree(app.state.video.temp_dir, ignore_errors=True)


app = FastAPI(
    title="video-to-srt API",
    version="4.0.0",
    description="影片語音轉字幕 REST API — 支援轉錄、翻譯、向量搜尋",
    lifespan=lifespan,
)


# ─── Endpoints ─────────────────────────────────────────────────


@app.get("/health")
async def health():
    """Health check — verifies server is running."""
    return {
        "status": "ok",
        "version": "4.0.0",
        "python": sys.version,
    }


@app.post("/transcribe")
async def transcribe(
    file: UploadFile = File(..., description="Video or audio file"),
    model: str = Form("base", description="Model size"),
    lang: str = Form("zh", description="Language code"),
    proof: bool = Form(False, description="Run proofreader"),
):
    """Transcribe an uploaded video/audio file to SRT subtitles."""
    state: AppState = app.state.video

    # Validate file extension
    valid_exts = {'.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv',
                  '.webm', '.m4v', '.mpg', '.mpeg', '.ts', '.3gp',
                  '.m4a', '.wav', '.mp3', '.aac', '.flac', '.ogg'}
    ext = Path(file.filename).suffix.lower()
    if ext not in valid_exts:
        raise HTTPException(400, f"Unsupported format: {ext}")

    # Save uploaded file
    input_path = state.output_dir / f"input{ext}"
    content = await file.read()
    input_path.write_bytes(content)

    try:
        # Step 1: Extract audio
        audio_path = state.output_dir / "audio.wav"
        extract_audio(str(input_path), str(audio_path))
        audio_duration = os.path.getsize(audio_path) / (16000 * 2)

        # Step 2: Transcribe
        t0 = time.time()
        segments, info = transcribe_faster_whisper(str(audio_path), model, lang)
        elapsed = time.time() - t0
        rtf = round(elapsed / max(audio_duration, 1), 2)

        # Post-process
        segments = merge_short_segments(segments)
        segments = split_long_segments(segments)

        # Step 3: Generate SRT
        srt_content = segments_to_srt(segments)

        lang_detected = info.language if info else "unknown"
        lang_prob = round(info.language_probability, 2) if info else 0

        # Prepare JSON data
        json_data = {
            "segments": segments,
            "model": model,
            "language": f"{lang_detected} ({lang_prob})",
            "rtf": rtf,
            "duration_s": round(audio_duration, 1),
        }

        return JSONResponse({
            "srt": srt_content,
            "json": json_data,
            "language": lang_detected,
            "language_probability": lang_prob,
            "rtf": rtf,
            "segments_count": len(segments),
            "duration_s": round(audio_duration, 1),
        })

    except VideoToSrtError as e:
        raise HTTPException(400, detail=str(e))
    except Exception as e:
        raise HTTPException(500, detail=str(e))
    finally:
        # Cleanup uploaded file
        if input_path.exists():
            input_path.unlink()
        if audio_path.exists():
            audio_path.unlink()
            audio_exists = True
        else:
            audio_exists = False


@app.post("/translate")
async def translate(
    srt_content: str = Form(..., description="SRT content to translate"),
    target_lang: str = Form("zh", description="Target language"),
    source_lang: str = Form("", description="Source language (empty = auto)"),
    bilingual: bool = Form(False, description="Output bilingual subtitles"),
    api_key: str = Form("", description="LLM API key (empty = use env var LLM_API_KEY)"),
    model: str = Form("gpt-4o-mini", description="LLM model name"),
    provider: str = Form("openai", description="API provider: openai | anthropic"),
):
    """Translate SRT subtitle content to another language."""
    api_base = os.environ.get("LLM_API_BASE", "")
    resolved_key = api_key or os.environ.get("LLM_API_KEY", "")
    if not resolved_key:
        raise HTTPException(400, "LLM_API_KEY not configured")

    blocks = parse_srt(srt_content)
    if not blocks:
        raise HTTPException(400, "No subtitle blocks found in SRT content")

    translated = translate_srt(
        blocks, target_lang, source_lang,
        provider, resolved_key, api_base, model,
        batch_size=10, delay=0.3,
    )
    out_blocks = build_output_blocks(blocks, translated, bilingual)
    result_srt = blocks_to_srt(out_blocks)

    return JSONResponse({
        "srt": result_srt,
        "blocks_count": len(blocks),
        "target_lang": target_lang,
        "source_lang": source_lang or "auto",
        "bilingual": bilingual,
    })


@app.get("/search")
async def search(
    query: str = Query(..., description="Search query"),
    top_k: int = Query(5, description="Number of results"),
    collection: str = Query("subtitles", description="Chroma collection name"),
    db_dir: str = Query("./chroma_db", description="Chroma DB directory"),
):
    """Search indexed subtitles using semantic vector search."""
    try:
        import chromadb
        from sentence_transformers import SentenceTransformer
    except ImportError:
        raise HTTPException(500, "chromadb or sentence-transformers not installed")

    db_path = Path(db_dir)
    if not db_path.exists():
        raise HTTPException(404, f"Chroma DB not found at {db_dir}")

    try:
        embedder = SentenceTransformer("BAAI/bge-small-zh-v1.5", device="cpu")
        client = chromadb.PersistentClient(path=str(db_path))
        collection_obj = client.get_collection(collection)
    except Exception as e:
        raise HTTPException(404, f"Collection '{collection}': {e}")

    query_emb = embedder.encode(query).tolist()
    results = collection_obj.query(
        query_embeddings=[query_emb],
        n_results=top_k,
    )

    items = []
    if results["ids"][0]:
        for i in range(len(results["ids"][0])):
            dist = results["distances"][0][i] if results.get("distances") else 0
            score = max(0.0, min(1.0, 1.0 - dist / 2.0))
            items.append({
                "id": results["ids"][0][i],
                "text": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "score": round(score, 4),
            })

    return JSONResponse({
        "query": query,
        "results": items,
        "count": len(items),
    })


# ─── CLI ────────────────────────────────────────────────────────


def main():
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="🎬 video-to-srt REST API")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address")
    args = parser.parse_args()

    print(f"  🎬 video-to-srt API server")
    print(f"  Docs:    http://localhost:{args.port}/docs")
    print(f"  Health:  http://localhost:{args.port}/health")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
