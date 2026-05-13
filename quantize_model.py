#!/usr/bin/env python3
"""
quantize_model.py — Generate quantized whisper.cpp models

Uses whisper-quantize.exe to produce smaller model files from an F16/F32
base model. Quantized models use less disk space and memory at a small
accuracy cost.

Usage:
    # Quantize base model with all types
    python quantize_model.py --model base

    # Specify types
    python quantize_model.py --model base --types q5_0 q8_0

    # Custom whisper.cpp path
    python quantize_model.py --model small --whisper-cpp ~/whisper.cpp

Available quantization types (accuracy ≈ size):
    q8_0  — 8-bit, best accuracy, ~50% size reduction
    q5_0  — 5-bit, good balance, ~60% reduction
    q5_1  — 5-bit variant, slightly better than q5_0
    q4_0  — 4-bit, most compact, ~75% reduction
    q4_1  — 4-bit variant, slightly better than q4_0
    q2_k  — 2-bit k-quant, extreme compression
    q3_k  — 3-bit k-quant
    q4_k  — 4-bit k-quant (recommended k-quant)
    q5_k  — 5-bit k-quant
    q6_k  — 6-bit k-quant
"""

import sys
import os
import subprocess
import argparse
from pathlib import Path


# ─── Config ──────────────────────────────────────────────────────

WHISPER_CPP_DEFAULT = Path.home() / ".claude" / "cache" / "whisper.cpp"
MODELS_DIR = "models"
BUILD_BIN_DIR = Path("build") / "bin"
QUANTIZE_BIN = "whisper-quantize.exe"

# Model file naming: ggml-{size}.bin (F16), after quantize: ggml-{size}-{type}.bin
MODEL_FILES = {
    "tiny":   "ggml-tiny.bin",
    "base":   "ggml-base.bin",
    "small":  "ggml-small.bin",
    "medium": "ggml-medium.bin",
    "large":  "ggml-large.bin",
}

QUANT_TYPES = [
    "q8_0", "q5_0", "q5_1", "q4_0", "q4_1",
    "q6_k", "q5_k", "q4_k", "q3_k", "q2_k",
]

QUANT_DESC = {
    "q8_0": "8-bit (best accuracy)",
    "q5_0": "5-bit (balanced)",
    "q5_1": "5-bit variant",
    "q4_0": "4-bit (most compact)",
    "q4_1": "4-bit variant",
    "q2_k": "2-bit k-quant",
    "q3_k": "3-bit k-quant",
    "q4_k": "4-bit k-quant (recommended)",
    "q5_k": "5-bit k-quant",
    "q6_k": "6-bit k-quant",
}


def find_quantize_bin(whisper_cpp_dir):
    """Locate whisper-quantize.exe."""
    candidates = [
        whisper_cpp_dir / BUILD_BIN_DIR / QUANTIZE_BIN,
        whisper_cpp_dir / "build" / QUANTIZE_BIN,
        whisper_cpp_dir / QUANTIZE_BIN,
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def find_model(whisper_cpp_dir, model_size):
    """Locate the model file to quantize."""
    model_name = MODEL_FILES.get(model_size)
    if not model_name:
        print(f"❌ Unknown model size: {model_size}")
        print(f"   Available: {', '.join(MODEL_FILES.keys())}")
        sys.exit(1)

    model_path = whisper_cpp_dir / MODELS_DIR / model_name
    if not model_path.exists():
        print(f"❌ Model not found: {model_path}")
        print("   Download first: download-ggml-model.cmd or .sh in models/")
        sys.exit(1)
    return model_path


def get_file_size(path):
    """Get file size in human-readable format."""
    size = path.stat().st_size
    if size > 1_000_000_000:
        return size, f"{size/1_000_000_000:.1f}GB"
    elif size > 1_000_000:
        return size, f"{size/1_000_000:.1f}MB"
    else:
        return size, f"{size/1_000:.1f}KB"


def run_quantize(quantize_bin, model_path, output_path, qtype):
    """Run whisper-quantize for a single type."""
    # Build env with MinGW DLLs in PATH
    env = os.environ.copy()
    if sys.platform == "win32":
        mingw_dirs = []
        gpp = Path(shutil.which("g++")) if shutil.which("g++") else None
        if gpp:
            d = str(gpp.parent)
            if d not in mingw_dirs:
                mingw_dirs.append(d)
        for p in [r"C:\msys64\mingw64\bin", r"C:\msys2\mingw64\bin",
                  r"C:\tools\msys64\mingw64\bin"]:
            if os.path.isdir(p):
                mingw_dirs.append(p)
        if mingw_dirs:
            env["PATH"] = os.pathsep.join(mingw_dirs) + os.pathsep + env.get("PATH", "")

    cmd = [str(quantize_bin), str(model_path), str(output_path), qtype]
    print(f"  Running: {quantize_bin.name} ... {qtype}")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=env)
    if result.returncode != 0:
        print(f"    ❌ Failed (exit {result.returncode})")
        if result.stderr:
            print(f"    stderr: {result.stderr[:200]}")
        return False

    # Print last line of output for size info
    for line in result.stderr.splitlines():
        if "quant size" in line.lower() or "size" in line.lower():
            print(f"    {line.strip()}")
    return True


def main():
    import shutil  # lazy import for Windows compat

    parser = argparse.ArgumentParser(
        description="🔧 whisper.cpp 模型量化工具 — 產生更小更快的量化模型",
    )
    parser.add_argument("--model", default="base",
                        choices=list(MODEL_FILES.keys()),
                        help="模型大小 (default: base)")
    parser.add_argument("--whisper-cpp", default=str(WHISPER_CPP_DEFAULT),
                        help=f"whisper.cpp 目錄 (default: {WHISPER_CPP_DEFAULT})")
    parser.add_argument("--types", nargs="+",
                        default=["q5_0", "q8_0"],
                        choices=QUANT_TYPES,
                        help="量化類型 (default: q5_0 q8_0)")
    parser.add_argument("--all", action="store_true",
                        help="產生所有量化類型")
    parser.add_argument("--dry-run", action="store_true",
                        help="僅顯示將執行的操作")

    args = parser.parse_args()
    types = QUANT_TYPES if args.all else args.types

    whisper_dir = Path(args.whisper_cpp).expanduser()
    if not whisper_dir.exists():
        print(f"❌ 目錄不存在: {whisper_dir}")
        sys.exit(1)

    quantize_bin = find_quantize_bin(whisper_dir)
    if quantize_bin is None:
        print(f"❌ 找不到 {QUANTIZE_BIN}")
        print("   請先編譯 whisper.cpp")
        sys.exit(1)

    model_path = find_model(whisper_dir, args.model)
    orig_size, orig_size_str = get_file_size(model_path)

    print(f"\n  whisper.cpp: {whisper_dir}")
    print(f"  量化工具:   {quantize_bin}")
    print(f"  原始模型:   {model_path.name} ({orig_size_str})")
    print(f"  量化類型:   {', '.join(types)}\n")

    results = {}
    for qtype in types:
        out_name = f"ggml-{args.model}-{qtype}.bin"
        out_path = model_path.parent / out_name

        if out_path.exists():
            _, sz = get_file_size(out_path)
            print(f"  ⚠️  已存在: {out_name} ({sz})，跳過")
            results[qtype] = out_path
            continue

        if args.dry_run:
            print(f"  [DRY-RUN] {model_path.name} → {out_name} ({qtype})")
            results[qtype] = None
            continue

        ok = run_quantize(quantize_bin, model_path, out_path, qtype)
        if ok and out_path.exists():
            results[qtype] = out_path
        else:
            results[qtype] = None

    # ── Summary ──
    print(f"\n{'='*55}")
    print(f"  量化結果 ({args.model})")
    print(f"{'='*55}")
    print(f"  {'類型':<8} {'大小':>10} {'壓縮比':>10}")
    print(f"  {'----':<8} {'----':>10} {'------':>10}")
    print(f"  {'原始':<8} {orig_size_str:>10} {'100%':>10}")

    for qtype in types:
        p = results.get(qtype)
        if args.dry_run and p is None:
            print(f"  {qtype:<8} {'(dry-run)':>10}")
        elif p and p.exists():
            _, sz = get_file_size(p)
            ratio = p.stat().st_size / max(orig_size, 1) * 100
            desc = QUANT_DESC.get(qtype, "")
            print(f"  {qtype:<8} {sz:>10} {ratio:>8.0f}%  {desc}")
        elif qtype in results:
            print(f"  {qtype:<8} {'失敗':>10}")

    print(f"\n✅ 完成")


if __name__ == "__main__":
    main()
