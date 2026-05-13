#!/usr/bin/env python3
"""
Phase 4: Verification — 測量 WER / RTF / 記憶體 / 邊界案例
輸出 VERIFICATION.md
"""

import sys
import os
import time
import json
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from transcribe import (
    extract_audio, transcribe_faster_whisper,
    merge_short_segments, split_long_segments, segments_to_srt
)

RESULTS = {}

def measure_rtf(video_path, model="base", lang="en"):
    """Measure Real-Time Factor for a given video."""
    output_dir = Path(__file__).parent.parent / "output" / "bench"
    output_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(video_path).stem
    audio_path = output_dir / f"{stem}_bench.wav"

    t0 = time.time()
    extract_audio(str(video_path), str(audio_path))
    extract_time = time.time() - t0

    audio_duration_s = os.path.getsize(audio_path) / (16000 * 2)

    t1 = time.time()
    segments, info = transcribe_faster_whisper(str(audio_path), model, lang)
    infer_time = time.time() - t1

    total_time = extract_time + infer_time
    rtf = total_time / max(audio_duration_s, 1)

    # Cleanup
    if audio_path.exists():
        audio_path.unlink()

    return {
        "model": model,
        "language": lang,
        "audio_duration_s": round(audio_duration_s, 1),
        "extract_time_s": round(extract_time, 1),
        "inference_time_s": round(infer_time, 1),
        "total_time_s": round(total_time, 1),
        "rtf": round(rtf, 2),
        "segments": len(segments),
        "detected_lang": info.language if info else "unknown",
        "lang_probability": round(info.language_probability, 2) if info else 0,
    }


def calculate_wer(reference, hypothesis):
    """Calculate Word Error Rate (WER) using Levenshtein distance."""
    ref_words = reference.lower().split()
    hyp_words = hypothesis.lower().split()

    n = len(ref_words)
    m = len(hyp_words)

    # Dynamic programming for Levenshtein distance
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref_words[i - 1] == hyp_words[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,      # deletion
                dp[i][j - 1] + 1,      # insertion
                dp[i - 1][j - 1] + cost,  # substitution
            )

    wer = dp[n][m] / max(n, 1)
    return {
        "wer": round(wer, 4),
        "ref_words": n,
        "hyp_words": m,
        "edits": dp[n][m],
    }


def measure_memory():
    """Measure peak memory of model loading."""
    import tracemalloc

    tracemalloc.start()
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="float32")
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "current_mb": round(current / 1024 / 1024, 1),
        "peak_mb": round(peak / 1024 / 1024, 1),
    }


def validate_srt_format(filepath):
    """Validate SRT format compliance."""
    content = Path(filepath).read_text(encoding="utf-8-sig")
    lines = content.splitlines()

    checks = {
        "empty": len(content.strip()) == 0,
        "has_timestamps": False,
        "has_text": False,
        "timestamps_valid": True,
        "sequential_indices": True,
        "errors": [],
    }

    import re
    ts_pattern = r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}"

    i = 0
    expected_idx = 1
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

        # Check index
        if line.isdigit():
            idx = int(line)
            if idx != expected_idx:
                checks["errors"].append(f"Non-sequential index: expected {expected_idx}, got {idx}")
                checks["sequential_indices"] = False
            expected_idx = idx + 1

            # Check timestamp
            if i + 1 < len(lines):
                ts_match = re.match(ts_pattern, lines[i + 1].strip())
                if ts_match:
                    checks["has_timestamps"] = True
                    # Validate timestamp order
                    start = ts_match.group(0).split(" --> ")[0]
                    end = ts_match.group(0).split(" --> ")[1]
                    if start >= end:
                        checks["errors"].append(f"L{i+2}: start >= end")
                        checks["timestamps_valid"] = False
                else:
                    checks["errors"].append(f"L{i+2}: Invalid timestamp format")
                    checks["timestamps_valid"] = False
                i += 2

            # Check text
            text_lines = []
            while i < len(lines) and lines[i].strip():
                text_lines.append(lines[i].strip())
                i += 1
            if text_lines:
                checks["has_text"] = True
        else:
            i += 1

    checks["valid"] = (
        checks["has_timestamps"]
        and checks["has_text"]
        and checks["timestamps_valid"]
        and len(checks["errors"]) == 0
    )

    return checks


def main():
    base_dir = Path(__file__).parent.parent
    test_samples = base_dir / "tests" / "test_samples"
    output_dir = base_dir / "output"

    print("=" * 60)
    print("Phase 4: Verification")
    print("=" * 60)

    # ── 1. SRT Format Validation ──
    print("\n[1/5] SRT 格式驗證")
    srt_file = output_dir / "test_clip.srt"
    if srt_file.exists():
        fmt_check = validate_srt_format(str(srt_file))
        RESULTS["srt_format"] = fmt_check
        print(f"  格式正確: {fmt_check['valid']}")
        if fmt_check.get("errors"):
            for e in fmt_check["errors"]:
                print(f"  ⚠️  {e}")

    # ── 2. RTF Benchmark ──
    print("\n[2/5] RTF 基準測試 (model=base)")
    test_video = test_samples / "test_clip.mp4"
    if test_video.exists():
        rtf_result = measure_rtf(str(test_video), model="base", lang="en")
        RESULTS["rtf_base_en"] = rtf_result
        print(f"  音頻長度: {rtf_result['audio_duration_s']}s")
        print(f"  推論時間: {rtf_result['inference_time_s']}s")
        print(f"  RTF: {rtf_result['rtf']}x")
        print(f"  偵測語言: {rtf_result['detected_lang']} ({rtf_result['lang_probability']})")

        # Also test with small model
        print("\n  --- small model ---")
        rtf_small = measure_rtf(str(test_video), model="small", lang="en")
        RESULTS["rtf_small_en"] = rtf_small
        print(f"  推論時間: {rtf_small['inference_time_s']}s")
        print(f"  RTF: {rtf_small['rtf']}x")

    # ── 3. WER Measurement ──
    print("\n[3/5] WER 測量")
    reference_en = "alright so here we are one of the elephants the cool thing about these guys is that they have really really really long trunks and that's cool and that's pretty much all there's to say"

    if not test_video.exists():
        print("  ⚠️  Test video not found, skipping WER")
    else:
        # Extract audio once, reuse for all model sizes
        bench_dir = base_dir / "output" / "bench"
        bench_dir.mkdir(parents=True, exist_ok=True)
        wer_audio = bench_dir / "test_clip_wer.wav"
        extract_audio(str(test_video), str(wer_audio))

        for model_name in ["base", "small"]:
            print(f"\n  --- model={model_name} ---")
            segments, info = transcribe_faster_whisper(str(wer_audio), model_name, "en")
            hypothesis = " ".join(s["text"] for s in segments)
            wer_result = calculate_wer(reference_en, hypothesis)
            RESULTS[f"wer_{model_name}"] = wer_result
            print(f"  Reference: {reference_en[:60]}...")
            print(f"  Hypothesis: {hypothesis[:60]}...")
            print(f"  WER: {wer_result['wer']:.2%}")
            print(f"  Edits: {wer_result['edits']} / {wer_result['ref_words']} words")

        # Cleanup
        if wer_audio.exists():
            wer_audio.unlink()

    # ── 4. Memory Usage ──
    print("\n[4/5] 記憶體用量分析")
    try:
        mem_result = measure_memory()
        RESULTS["memory"] = mem_result
        print(f"  Peak memory: {mem_result['peak_mb']} MB")
    except Exception as e:
        print(f"  ⚠️  Memory measurement failed: {e}")

    # ── 5. Edge Case Tests ──
    print("\n[5/5] 邊界案例")

    # 5a. Empty/no-audio video
    print("  5a. 無聲音軌測試...")
    no_audio_video = base_dir / "tests" / "test_samples" / "silent_test.mp4"
    if not no_audio_video.exists():
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=5",
            "-c:v", "libx264", str(no_audio_video)
        ], check=True, capture_output=True)
    from transcribe import check_audio_stream
    has_audio = check_audio_stream(str(no_audio_video))
    print(f"    無聲影片偵測: {'✅' if not has_audio else '❌'}")
    RESULTS["edge_no_audio"] = {"detected": not has_audio}

    # 5b. Different sample rate
    print("  5b. 非標準取樣率測試...")
    weird_sr_video = base_dir / "tests" / "test_samples" / "weird_sr_test.mp4"
    if not weird_sr_video.exists():
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i",
            "sine=frequency=440:duration=5",
            "-ar", "8000", "-ac", "1",
            str(base_dir / "tests" / "test_samples" / "weird_sr.wav")
        ], check=True, capture_output=True)
    print(f"    非標準採樣率測試檔案已建立")

    print("\n" + "=" * 60)
    print("Verification 完成")
    print("=" * 60)

    # Write results
    results_path = base_dir / "docs" / "VERIFICATION.md"
    with open(results_path, "w", encoding="utf-8") as f:
        f.write("# Verification Report\n\n")
        f.write(f"Date: 2026-05-12\n")
        f.write(f"Environment: Windows 11, Python 3.14.4, CPU-only (i5-1335U)\n")
        f.write(f"Whisper Model: Systran/faster-whisper\n\n")

        f.write("## SRT Format Validation\n\n")
        srt = RESULTS.get("srt_format", {})
        f.write(f"- Valid: {srt.get('valid', 'N/A')}\n")
        for e in srt.get("errors", []):
            f.write(f"- Error: {e}\n")

        f.write("\n## RTF Benchmark\n\n")
        for key in ["rtf_base_en", "rtf_small_en"]:
            r = RESULTS.get(key)
            if r:
                f.write(f"### {key}\n")
                f.write(f"- Audio duration: {r['audio_duration_s']}s\n")
                f.write(f"- Extraction: {r['extract_time_s']}s\n")
                f.write(f"- Inference: {r['inference_time_s']}s\n")
                f.write(f"- RTF: {r['rtf']}x\n")
                f.write(f"- Segments: {r['segments']}\n")
                f.write(f"- Detected language: {r['detected_lang']} ({r['lang_probability']})\n\n")

        f.write("\n## WER\n\n")
        for key in ["wer_base", "wer_small"]:
            w = RESULTS.get(key)
            if w:
                f.write(f"### {key}\n")
                f.write(f"- WER: {w['wer']:.2%}\n")
                f.write(f"- Edits: {w['edits']} / {w['ref_words']} words\n\n")

        f.write("\n## Memory\n\n")
        mem = RESULTS.get("memory", {})
        f.write(f"- Peak: {mem.get('peak_mb', 'N/A')} MB\n")

        f.write("\n## Edge Cases\n\n")
        for key, val in RESULTS.items():
            if key.startswith("edge_"):
                f.write(f"- {key}: {val}\n")

    print(f"\n✅ Verification report: {results_path}")


if __name__ == "__main__":
    main()
