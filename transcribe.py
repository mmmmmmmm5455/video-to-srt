#!/usr/bin/env python3
"""
video-to-srt: 影片語音自動轉字幕 Pipeline
SPEC v2.0 — Phase 2 Core Pipeline

Usage:
    python transcribe.py input.mp4 [--model base] [--lang zh] [--output-dir ./output]
    python transcribe.py input.mp4 --proof              # 自動校對
    python transcribe.py input.mp4 --whisper-cpp ./bin   # 優先使用 whisper.cpp

Exit codes:
    0  — Success
    1  — Input error (file not found, unsupported format)
    2  — Processing error (ffmpeg failure)
    3  — Inference error (model loading, transcription failure)
    4  — Output error (SRT generation, disk full)
"""

import sys
import os
import json
import subprocess
import argparse
import shutil
import time
import concurrent.futures
from pathlib import Path


# ─── Error Taxonomy (E-1 ~ E-4) ─────────────────────────────────────

class VideoToSrtError(Exception):
    """Base exception for pipeline errors."""
    def __init__(self, message, code, hint=""):
        super().__init__(message)
        self.code = code
        self.hint = hint


class InputError(VideoToSrtError):
    """E-1: Input errors."""
    def __init__(self, message, hint=""):
        super().__init__(message, code=1, hint=hint)


class ProcessingError(VideoToSrtError):
    """E-2: Processing errors."""
    def __init__(self, message, hint=""):
        super().__init__(message, code=2, hint=hint)


class InferenceError(VideoToSrtError):
    """E-3: Inference errors."""
    def __init__(self, message, hint=""):
        super().__init__(message, code=3, hint=hint)


class OutputError(VideoToSrtError):
    """E-4: Output errors."""
    def __init__(self, message, hint=""):
        super().__init__(message, code=4, hint=hint)


# ─── Step 1: Audio Extraction ───────────────────────────────────────

SUPPORTED_FORMATS = {'.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv',
                     '.webm', '.m4v', '.mpg', '.mpeg', '.ts', '.3gp',
                     '.m4a', '.wav', '.mp3', '.aac', '.flac', '.ogg'}


def check_audio_stream(video_path):
    """Check if video has an audio stream (E-1: no audio track)."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "a",
        "-show_entries", "stream=codec_type",
        "-of", "csv=p=0",
        str(video_path)
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if not result.stdout.strip():
        return False
    return True


def get_audio_info(video_path):
    """Get audio stream info for diagnostics."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,channels,codec_name",
        "-of", "json",
        str(video_path)
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None


def extract_audio(video_path, audio_path):
    """Step 1: Extract audio track to 16kHz mono WAV using ffmpeg."""
    if not shutil.which("ffmpeg"):
        raise ProcessingError(
            "ffmpeg not found in PATH",
            hint="Install ffmpeg: winget install Gyan.FFmpeg"
        )

    if not os.path.exists(video_path):
        raise InputError(f"File not found: {video_path}")

    ext = Path(video_path).suffix.lower()
    if ext not in SUPPORTED_FORMATS:
        raise InputError(
            f"Unsupported format: {ext}",
            hint=f"Supported: {', '.join(sorted(SUPPORTED_FORMATS))}"
        )

    # Check audio stream
    if not check_audio_stream(video_path):
        raise InputError(
            "No audio stream found in video",
            hint="The video may be a silent/animated file without audio"
        )

    # Get audio info for logging
    info = get_audio_info(video_path)
    if info and info.get("streams"):
        s = info["streams"][0]
        sr = s.get("sample_rate", "unknown")
        ch = s.get("channels", "unknown")
        codec = s.get("codec_name", "unknown")
        print(f"      Original audio: {codec}, {sr}Hz, {ch} channels")

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vn",
        "-ar", "16000",
        "-ac", "1",
        "-f", "wav",
        str(audio_path)
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        raise ProcessingError(
            f"ffmpeg failed: {e.stderr[:200]}",
            hint="Try re-encoding the video or check if the file is corrupted"
        )

    audio_size = os.path.getsize(audio_path)
    if audio_size < 1000:
        raise ProcessingError(
            f"Extracted audio too small ({audio_size} bytes)",
            hint="The video may contain near-silent audio"
        )


# ─── Model Cache (batch mode: avoid re-loading per file) ────────────

_model_cache = {}
MODEL_CACHE_MAX = 3


def _get_model(model_size, compute_type="float32"):
    """Get or create a cached WhisperModel instance."""
    key = (model_size, compute_type)
    if key in _model_cache:
        return _model_cache[key]
    from faster_whisper import WhisperModel
    model = WhisperModel(model_size, device="cpu", compute_type=compute_type)
    # Evict oldest if at capacity
    if len(_model_cache) >= MODEL_CACHE_MAX:
        _model_cache.pop(next(iter(_model_cache)))
    _model_cache[key] = model
    return model


# ─── Step 2: Transcription ──────────────────────────────────────────

def _resolve_lang(language):
    """Convert 'auto' to None (per-segment detection), pass through otherwise."""
    return None if language and language.lower() == "auto" else language


def transcribe_faster_whisper(audio_path, model_size, language):
    """Step 2a: Transcribe using faster-whisper (path A)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise InferenceError(
            "faster-whisper not installed",
            hint="pip install faster-whisper"
        )

    model = _get_model(model_size, "float32")
    segments, info = model.transcribe(
        str(audio_path),
        language=_resolve_lang(language),
        beam_size=5,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500)
    )

    result = []
    for seg in segments:
        result.append({
            "start": seg.start,
            "end": seg.end,
            "text": seg.text.strip()
        })

    return result, info


def _find_whisper_cpp_bin(whisper_cpp_dir):
    """Find the whisper.cpp transcription binary."""
    candidates = [
        Path(whisper_cpp_dir) / "build" / "bin" / "whisper-cli",
        Path(whisper_cpp_dir) / "whisper-cli",
        Path(whisper_cpp_dir) / "build" / "bin" / "main",
        Path(whisper_cpp_dir) / "main",
    ]
    for c in candidates:
        if c.exists():
            return c
        if c.with_suffix(".exe").exists():
            return c.with_suffix(".exe")
    return None


def transcribe_whisper_cpp(whisper_cpp_dir, audio_path, model_path, language):
    """Step 2b: Transcribe using whisper.cpp binary (path B)."""
    main_bin = _find_whisper_cpp_bin(whisper_cpp_dir)
    if main_bin is None:
        raise InferenceError(
            f"whisper.cpp main binary not found in {whisper_cpp_dir}",
            hint="Build whisper.cpp first: cmake -B build && cmake --build build"
        )

    output_dir = Path(audio_path).parent
    output_base = output_dir / "whisper_cpp_output"

    # Ensure MinGW runtime DLLs are findable (Windows Git Bash / MSYS2)
    env = os.environ.copy()
    if sys.platform == "win32":
        mingw_dirs = []
        # Find via g++ location (WinGet MinGW, MSYS2, etc.)
        gpp = shutil.which("g++")
        if gpp:
            d = os.path.dirname(os.path.realpath(gpp))
            if d not in mingw_dirs:
                mingw_dirs.append(d)
        # Check common MSYS2 install locations
        for p in [r"C:\msys64\mingw64\bin", r"C:\msys2\mingw64\bin",
                  r"C:\tools\msys64\mingw64\bin"]:
            if os.path.isdir(p):
                mingw_dirs.append(p)
        if mingw_dirs:
            env["PATH"] = os.pathsep.join(mingw_dirs) + os.pathsep + env.get("PATH", "")

    cmd = [
        str(main_bin),
        "-m", str(model_path),
        "-f", str(audio_path),
        "-l", language,
        "--vad",
        "-oj",
        "-of", str(output_base),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=600, env=env)
    except subprocess.CalledProcessError as e:
        raise InferenceError(
            f"whisper.cpp failed: {e.stderr[:200]}",
            hint="Check if the model file exists and matches the audio format"
        )
    except subprocess.TimeoutExpired:
        raise InferenceError(
            "whisper.cpp timed out (>10 minutes)",
            hint="Audio may be too long; try splitting or use faster-whisper instead"
        )

    json_path = output_dir / f"{output_base.name}.json"
    if json_path.exists():
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
        raw = data.get("transcription", [])
        # Normalize whisper.cpp format to pipeline format
        normalized = []
        for seg in raw:
            offsets = seg.get("offsets", {})
            normalized.append({
                "start": offsets.get("from", 0) / 1000.0,
                "end": offsets.get("to", 0) / 1000.0,
                "text": seg.get("text", "").strip(),
            })
        return normalized, None

    # Fallback: parse output file
    txt_path = output_dir / f"{output_base.name}.txt"
    if txt_path.exists():
        text = txt_path.read_text(encoding="utf-8").strip()
        if text:
            return [{"start": 0, "end": 0, "text": text}], None

    raise InferenceError("whisper.cpp produced no output")


# ─── Step 2c: ONNX Runtime backend (path C) ─────────────────────────


def transcribe_onnx(audio_path: str, model_size: str, language: str) -> tuple:
    """Step 2c: Transcribe using Optimum + ONNX Runtime.

    Requires: pip install optimum[onnxruntime]

    Falls back to CPU with INT8 quantization for speed.
    On Windows with DirectML: pip install optimum[onnxruntime-gpu]
    """
    try:
        from optimum.pipelines import pipeline
    except ImportError:
        raise InferenceError(
            "optimum not installed",
            hint="pip install optimum[onnxruntime]"
        )

    pipe = pipeline(
        "automatic-speech-recognition",
        model=f"openai/whisper-{model_size}",
        model_kwargs={"use_onnx": True},
        device=-1,  # CPU; use device=0 for CUDA/DirectML
    )

    generate_kwargs = {"task": "transcribe", "language": language}
    result = pipe(str(audio_path), generate_kwargs=generate_kwargs)

    segments = []
    if isinstance(result, dict) and "chunks" in result:
        for chunk in result["chunks"]:
            segments.append({
                "start": round(chunk.get("timestamp", (0, 0))[0], 2),
                "end": round(chunk.get("timestamp", (0, 0))[1], 2),
                "text": chunk.get("text", "").strip(),
            })
    else:
        text = result.get("text", "") if isinstance(result, dict) else str(result)
        segments.append({"start": 0, "end": 0, "text": text.strip()})

    return segments, None


# ─── Parallel Processing (Phase 5) ─────────────────────────────────

def split_audio_by_duration(audio_path, chunk_mins=10):
    """Split audio WAV into chunks of chunk_mins duration using ffmpeg."""
    chunk_dir = Path(audio_path).parent / "chunks"
    chunk_dir.mkdir(exist_ok=True)

    # Get total duration
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "csv=p=0",
        str(audio_path)
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    total_duration = float(result.stdout.strip())
    chunk_seconds = chunk_mins * 60
    n_chunks = max(1, int(total_duration / chunk_seconds) + 1)

    # Extract each chunk with segment muxer for clean cuts
    for i in range(n_chunks):
        start = i * chunk_seconds
        chunk_path = chunk_dir / f"chunk_{i:04d}.wav"
        cmd_chunk = [
            "ffmpeg", "-y",
            "-ss", str(start),
            "-i", str(audio_path),
            "-t", str(chunk_seconds),
            "-ar", "16000", "-ac", "1",
            "-f", "wav",
            str(chunk_path)
        ]
        subprocess.run(cmd_chunk, check=True, capture_output=True, text=True)
    return chunk_dir, n_chunks


def transcribe_chunk(args):
    """Transcribe a single audio chunk (for parallel exec)."""
    chunk_path, model_size, language, offset = args
    try:
        from faster_whisper import WhisperModel
        model = _get_model(model_size, "float32")
        segments, info = model.transcribe(
            str(chunk_path), language=_resolve_lang(language),
            beam_size=5, vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500)
        )
        result = []
        for seg in segments:
            result.append({
                "start": seg.start + offset,
                "end": seg.end + offset,
                "text": seg.text.strip()
            })
        return result
    except Exception as e:
        return [{"error": str(e)}]


def transcribe_parallel(audio_path, model_size, language, chunk_mins=10, max_workers=None):
    """Split audio and transcribe chunks in parallel."""
    chunk_dir, n_chunks = split_audio_by_duration(audio_path, chunk_mins)
    chunk_seconds = chunk_mins * 60
    if max_workers is None:
        max_workers = min(n_chunks, 4)

    # Build argument tuples (chunk_path, model, lang, offset_seconds)
    args_list = []
    for i in range(n_chunks):
        chunk_path = chunk_dir / f"chunk_{i:04d}.wav"
        offset = i * chunk_seconds
        args_list.append((str(chunk_path), model_size, language, offset))

    all_segments = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(transcribe_chunk, a) for a in args_list]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            all_segments.extend(result)

    # Cleanup chunk files
    for f in chunk_dir.glob("chunk_*.wav"):
        f.unlink()
    try:
        chunk_dir.rmdir()
    except OSError:
        pass

    # Sort by start time
    all_segments.sort(key=lambda s: s["start"])

    # Check for errors
    errors = [s for s in all_segments if "error" in s]
    if errors:
        for e in errors:
            print(f"  ⚠️  Chunk error: {e['error']}")
        all_segments = [s for s in all_segments if "error" not in s]

    return all_segments, None


def find_whisper_cpp():
    """Auto-detect whisper.cpp build directory."""
    candidates = [
        Path.home() / ".claude" / "cache" / "whisper.cpp",
        Path.home() / "whisper.cpp",
        Path("/opt/whisper.cpp"),
    ]
    for base in candidates:
        bin_dir = base / "build" / "bin"
        if (bin_dir / "whisper-cli.exe").exists() or (bin_dir / "whisper-cli").exists():
            return str(base)
    return None


# ─── Step 3: SRT Generation ────────────────────────────────────────

def fmt_timestamp(seconds):
    """Convert seconds to SRT timestamp format: HH:MM:SS,mmm."""
    if seconds < 0:
        seconds = 0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def merge_short_segments(segments, min_duration=0.5):
    """Merge segments shorter than min_duration into adjacent segments."""
    if not segments:
        return []
    merged = [segments[0]]
    for seg in segments[1:]:
        duration = seg["end"] - seg["start"]
        if duration < min_duration:
            # Merge into previous segment
            merged[-1]["end"] = seg["end"]
            merged[-1]["text"] += " " + seg["text"]
        else:
            merged.append(seg)
    return merged


def split_long_segments(segments, max_chars=80):
    """Split long text into multiple segments for readability."""
    result = []
    for seg in segments:
        text = seg["text"]
        duration = seg["end"] - seg["start"]
        if len(text) > max_chars and duration > 2:
            # Simple split at sentence boundary
            import re
            parts = re.split(r'([。！？.!?])', text)
            i = 0
            chunk = ""
            seg_duration = duration / max(1, len([p for p in parts if p.strip()]))
            current_start = seg["start"]
            while i < len(parts):
                chunk += parts[i]
                if parts[i] in '。！？.!?' or i == len(parts) - 1:
                    chunk = chunk.strip()
                    if chunk:
                        result.append({
                            "start": current_start,
                            "end": current_start + seg_duration,
                            "text": chunk
                        })
                        current_start += seg_duration
                    chunk = ""
                i += 1
        else:
            result.append(seg)
    return result


def segments_to_srt(segments):
    """Convert segments array to SRT format string."""
    lines = []
    for i, seg in enumerate(segments, 1):
        text = seg["text"].strip()
        if not text:
            continue
        lines.append(str(i))
        lines.append(f"{fmt_timestamp(seg['start'])} --> {fmt_timestamp(seg['end'])}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines)


# ─── Main Pipeline ─────────────────────────────────────────────────

def run_pipeline(args):
    """Execute the full video-to-SRT pipeline."""
    input_path = Path(args.input)
    if not input_path.exists():
        raise InputError(f"File not found: {args.input}")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    stem = input_path.stem
    audio_path = output_dir / f"{stem}.wav"
    srt_path = output_dir / f"{stem}.srt"
    json_path = output_dir / f"{stem}.json"

    # ── Step 1: Extract Audio ──
    print(f"[1/3] 抽取音軌 → {audio_path}")
    t0 = time.time()
    extract_audio(str(input_path), str(audio_path))
    audio_duration_s = os.path.getsize(audio_path) / (16000 * 2)  # approx
    print(f"      音軌長度: ~{audio_duration_s:.0f}s ({time.time()-t0:.1f}s)")

    # ── Step 2: Transcribe ──
    print(f"[2/3] 語音轉文字 (model={args.model}, lang={args.lang})")
    t1 = time.time()

    if args.whisper_cpp:
        model_path = Path(args.whisper_cpp) / "models" / f"ggml-{args.model}.bin"
        segments, info = transcribe_whisper_cpp(
            args.whisper_cpp, str(audio_path), str(model_path), args.lang
        )
        lang_str = "whisper.cpp"
        prob_str = ""
    elif args.onnx:
        segments, info = transcribe_onnx(str(audio_path), args.model, args.lang)
        lang_str = "onnx"
        prob_str = ""
    elif args.parallel:
        audio_duration_mins = audio_duration_s / 60
        chunk_mins = min(args.chunk_mins, max(1, int(audio_duration_mins)))
        print(f"      并行模式: {max(1, min(int(audio_duration_mins / chunk_mins), 4))} workers, {chunk_mins}min/chunk")
        segments, info = transcribe_parallel(
            str(audio_path), args.model, args.lang,
            chunk_mins=chunk_mins
        )
        lang_str = "parallel"
        prob_str = ""
    else:
        try:
            segments, info = transcribe_faster_whisper(
                str(audio_path), args.model, args.lang
            )
        except VideoToSrtError as e:
            if audio_path.exists():
                audio_path.unlink()
            raise

        lang_str = f"{info.language} ({info.language_probability:.1%})" if info else "unknown"
        prob_str = ""

    elapsed = time.time() - t1
    rtf = elapsed / max(audio_duration_s, 1)
    print(f"      語言: {lang_str}")
    print(f"      段落: {len(segments)}")
    print(f"      耗時: {elapsed:.1f}s (RTF: {rtf:.2f}x)")

    # Apply post-processing
    segments = merge_short_segments(segments)
    segments = split_long_segments(segments)

    # ── Step 3: Generate SRT ──
    print(f"[3/3] 生成 SRT → {srt_path}")
    srt_content = segments_to_srt(segments)

    if not srt_content.strip():
        # E-3: No speech detected
        srt_content = ""
        print("  ⚠️  警告: 未偵測到語音內容，輸出空 SRT")
    else:
        print(f"      字幕行數: {srt_content.count(chr(10)) + 1}")

    # Write SRT with UTF-8 BOM for better compatibility
    srt_path.write_text(srt_content, encoding="utf-8-sig")

    # Save raw segments JSON for proofreading
    json.dump(
        {
            "segments": segments,
            "model": args.model,
            "language": lang_str,
            "rtf": round(rtf, 2),
            "duration_s": round(audio_duration_s, 1),
        },
        open(json_path, "w", encoding="utf-8"),
        ensure_ascii=False,
        indent=2,
    )

    # Clean up audio
    if audio_path.exists():
        audio_path.unlink()

    print(f"\n✅ 完成! 字幕檔案: {srt_path}")

    # Auto-proofread if requested
    if args.proof:
        proofread(str(srt_path))

    return str(srt_path)


def proofread(srt_path):
    """Run subtitle proofreading (Phase 3 integration)."""
    proofread_script = Path(__file__).parent / "proofread.py"
    if proofread_script.exists():
        print(f"\n[校對] 執行 subtitle-proof...")
        subprocess.run(
            [sys.executable, str(proofread_script), srt_path, "--fix"],
            check=False,
        )


def expand_inputs(input_pattern):
    """Expand glob pattern or directory to list of video files."""
    p = Path(input_pattern)

    # Directory: find all supported video files
    if p.is_dir():
        files = []
        for ext in SUPPORTED_FORMATS:
            files.extend(sorted(p.glob(f"*{ext}")))
        return files

    # Glob pattern (contains wildcard)
    if "*" in input_pattern or "?" in input_pattern:
        return sorted(Path().glob(input_pattern))

    # Single file
    return [p]


def main():
    parser = argparse.ArgumentParser(
        description="🎬 影片語音自動轉字幕 Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python transcribe.py video.mp4
  python transcribe.py video.mp4 --model small --lang ja
  python transcribe.py video.mp4 --proof
  python transcribe.py video.mp4 --whisper-cpp ./whisper.cpp-master
  python transcribe.py long_video.mp4 --parallel --chunk-mins 15
  python transcribe.py ./videos/                    # batch: 處理整個目錄
  python transcribe.py "*.mp4"                      # batch: glob 模式
  python transcribe.py video.mkv --lang auto        # 混合語言自動偵測
        """,
    )
    parser.add_argument("input", help="輸入影片路徑、目錄或 glob 模式")
    parser.add_argument(
        "--model", default="base",
        choices=["tiny", "base", "small", "medium", "large-v3"],
        help="Whisper 模型大小 (default: base)",
    )
    parser.add_argument(
        "--lang", default="zh",
        help="語言代碼 (zh/en/ja/ko/auto)",
    )
    parser.add_argument(
        "--output-dir", default="./output",
        help="輸出目錄 (default: ./output)",
    )
    parser.add_argument(
        "--proof", action="store_true",
        help="自動校對字幕",
    )
    parser.add_argument(
        "--whisper-cpp", nargs="?", const="auto", default=None,
        help="whisper.cpp 目錄路徑（不加路徑則自動偵測）",
    )
    parser.add_argument(
        "--parallel", action="store_true",
        help="長影片并行處理（自動分割音頻並行轉錄）",
    )
    parser.add_argument(
        "--chunk-mins", type=int, default=10,
        help="并行處理時每段音頻長度（分鐘，預設 10）",
    )
    parser.add_argument(
        "--onnx", action="store_true",
        help="使用 Optimum + ONNX Runtime 後端",
    )

    args = parser.parse_args()

    # Auto-detect whisper.cpp
    if args.whisper_cpp == "auto":
        detected = find_whisper_cpp()
        if detected:
            args.whisper_cpp = detected
            print(f"  🔍 自動偵測 whisper.cpp: {detected}")
        else:
            print("  ⚠️  --whisper-cpp 自動偵測失敗（未找到編譯的 whisper.cpp）")
            args.whisper_cpp = None

    # Auto-fallback: use whisper.cpp if faster-whisper fails and whisper.cpp is available
    if args.whisper_cpp is None and find_whisper_cpp():
        pass  # only use if explicitly requested

    inputs = expand_inputs(args.input)
    if not inputs:
        print(f"❌ 錯誤: 找不到符合 {args.input} 的影片檔案")
        sys.exit(1)

    total = len(inputs)
    failed = 0
    for i, video_path in enumerate(inputs, 1):
        if total > 1:
            print(f"\n{'='*50}")
            print(f"[{i}/{total}] {video_path.name}")
            print(f"{'='*50}")
        args.input = str(video_path)
        try:
            run_pipeline(args)
        except VideoToSrtError as e:
            print(f"❌ {e}")
            failed += 1
        except KeyboardInterrupt:
            print("\n⚠️  中斷")
            sys.exit(130)

    if total > 1:
        print(f"\n{'='*50}")
        print(f"批次處理完成: {total-failed}/{total} 成功", end="")
        if failed:
            print(f", {failed} 失敗")
        else:
            print()

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
