#!/usr/bin/env python3
"""
translate.py — SRT subtitle translation via LLM API

Translate subtitle files while preserving timing information.
Supports OpenAI, Anthropic, and OpenAI-compatible APIs.

Usage:
    # Translate single SRT to Chinese
    python translate.py input.srt --target-lang zh

    # Bilingual output (original + translation side by side)
    python translate.py input.srt --target-lang ja --bilingual

    # Use Anthropic Claude
    python translate.py input.srt --target-lang en --provider anthropic

    # Batch translate directory
    python translate.py ./subtitles/*.srt --target-lang zh

Environment variables:
    LLM_API_KEY    API key (overridden by --api-key)
    LLM_API_BASE   API base URL (overridden by --api-base)
    LLM_MODEL      Model name (overridden by --model)
"""

import os
import sys
import re
import json
import time
import argparse
from pathlib import Path


# ─── SRT Parsing ─────────────────────────────────────────────────


def parse_srt(filepath):
    """Parse SRT file into list of blocks: {index, start, end, text}."""
    content = Path(filepath).read_text(encoding="utf-8-sig")
    blocks = []
    ts_pat = r"(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})"

    lines = content.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.isdigit() and i + 1 < len(lines):
            m = re.search(ts_pat, lines[i + 1].strip())
            if m:
                idx = int(line)
                start, end = m.groups()
                i += 2
                text_lines = []
                while i < len(lines) and lines[i].strip():
                    text_lines.append(lines[i].strip())
                    i += 1
                blocks.append({
                    "index": idx,
                    "start": start,
                    "end": end,
                    "text": "\n".join(text_lines),
                })
                continue
        i += 1
    return blocks


def blocks_to_srt(blocks):
    """Convert block list back to SRT string."""
    lines = []
    for b in blocks:
        lines.extend([str(b["index"]), f"{b['start']} --> {b['end']}", b["text"], ""])
    return "\n".join(lines)


# ─── LLM API Calls ───────────────────────────────────────────────


def _api_request(url, body, headers, timeout=120):
    """Make HTTP POST request and return parsed JSON."""
    import urllib.request
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def translate_batch_openai(texts, target_lang, source_lang, api_key, api_base, model):
    """Translate a batch of texts via OpenAI-compatible API."""
    src = source_lang or "auto-detected"
    system = (
        f"You are a professional subtitle translator. Translate from {src} to {target_lang}. "
        "Keep meaning accurate and natural. Preserve all line breaks. "
        "Return ONLY the translated texts, separated by ||| on a single line each."
    )
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": "\n---\n".join(texts)},
        ],
        "temperature": 0.3,
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    result = _api_request(f"{api_base.rstrip('/')}/chat/completions", body, headers)
    content = result["choices"][0]["message"]["content"]
    return [t.strip() for t in content.split("|||") if t.strip()]


def translate_batch_anthropic(texts, target_lang, source_lang, api_key, api_base, model):
    """Translate a batch of texts via Anthropic API."""
    src = source_lang or "auto-detected"
    system = (
        f"You are a professional subtitle translator. Translate from {src} to {target_lang}. "
        "Keep meaning accurate and natural. Preserve all line breaks. "
        "Return ONLY the translated texts, separated by ||| on a single line each."
    )
    body = {
        "model": model,
        "system": system,
        "messages": [{"role": "user", "content": "\n---\n".join(texts)}],
        "max_tokens": 4096,
        "temperature": 0.3,
    }
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    result = _api_request(f"{api_base.rstrip('/')}/messages", body, headers)
    content = result["content"][0]["text"]
    return [t.strip() for t in content.split("|||") if t.strip()]


# ─── Pipeline ────────────────────────────────────────────────────


def translate_srt(blocks, target_lang, source_lang, provider, api_key, api_base, model, batch_size=10, delay=0.5):
    """Translate all blocks in batches."""
    translated = []
    total = len(blocks)
    translate_fn = translate_batch_anthropic if provider == "anthropic" else translate_batch_openai

    for i in range(0, total, batch_size):
        batch_texts = [b["text"] for b in blocks[i:i + batch_size]]
        end = min(i + batch_size, total)
        print(f"  ﹒ [{i+1}–{end}/{total}] 翻譯中...")
        try:
            result = translate_fn(batch_texts, target_lang, source_lang, api_key, api_base, model)
            if len(result) != len(batch_texts):
                print(f"    ⚠️ 返回數量不符 ({len(result)} vs {len(batch_texts)})，填充原文")
                while len(result) < len(batch_texts):
                    result.append(batch_texts[len(result)])
            translated.extend(result)
        except Exception as e:
            print(f"    ❌ 翻譯失敗: {e}，保留原文")
            translated.extend(batch_texts)
        if i + batch_size < total:
            time.sleep(delay)

    return translated


def build_output_blocks(blocks, translated, bilingual):
    """Build output block list (bilingual or translated-only)."""
    out = []
    for i, (b, t) in enumerate(zip(blocks, translated), 1):
        text = f"{b['text']}\n{t}" if bilingual else t
        out.append({"index": i, "start": b["start"], "end": b["end"], "text": text})
    return out


# ─── CLI ─────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="🌐 SRT 字幕翻譯 — 使用 LLM API 翻譯字幕，保留時間軸",
    )
    parser.add_argument("input", nargs="+", help="SRT 檔案或 glob 模式")
    parser.add_argument("--target-lang", default="zh", help="目標語言 (default: zh)")
    parser.add_argument("--source-lang", default="", help="原始語言 (留空 = 自動)")
    parser.add_argument("--output-dir", default="./output/translated", help="輸出目錄")
    parser.add_argument("--bilingual", action="store_true", help="雙語字幕（原文+翻譯）")
    parser.add_argument("--provider", default="openai", choices=["openai", "anthropic"], help="LLM provider")
    parser.add_argument("--model", default="", help="模型名稱 (留空 = provider 預設)")
    parser.add_argument("--api-key", default="", help="API key (留空 = 讀取環境變數 LLM_API_KEY)")
    parser.add_argument("--api-base", default="", help="API base URL (留空 = provider 預設)")
    parser.add_argument("--batch-size", type=int, default=10, help="每批段落數 (default: 10)")
    parser.add_argument("--delay", type=float, default=0.5, help="批次間延遲秒數")

    args = parser.parse_args()

    # Resolve API config
    api_key = args.api_key or os.environ.get("LLM_API_KEY", "")
    api_base = args.api_base or os.environ.get("LLM_API_BASE", "")
    model = args.model or os.environ.get("LLM_MODEL", "")

    if not api_key:
        print("❌ 需要 API key: --api-key 或環境變數 LLM_API_KEY")
        sys.exit(1)

    defaults = {
        "openai":   ("https://api.openai.com/v1", "gpt-4o-mini"),
        "anthropic": ("https://api.anthropic.com", "claude-sonnet-4-20250514"),
    }
    if not api_base:
        api_base = defaults.get(args.provider, defaults["openai"])[0]
    if not model:
        model = defaults.get(args.provider, defaults["openai"])[1]

    print(f"  Provider: {args.provider}  |  Model: {model}")
    print(f"  {args.source_lang or 'auto'} → {args.target_lang}  |  Bilingual: {'yes' if args.bilingual else 'no'}")

    # Collect input files
    srt_files = []
    for p in args.input:
        pp = Path(p)
        if pp.exists() and pp.suffix.lower() == ".srt":
            srt_files.append(pp)
        elif "*" in p or "?" in p:
            import glob
            srt_files.extend(sorted(Path(f) for f in glob.glob(p) if f.endswith(".srt")))

    if not srt_files:
        print("❌ 找不到符合的 SRT 檔案")
        sys.exit(1)

    print(f"\n  找到 {len(srt_files)} 個 SRT 檔案\n")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for fp in srt_files:
        print(f"── {fp.name} ──")
        blocks = parse_srt(str(fp))
        if not blocks:
            print("  ⚠️ 無內容，跳過\n")
            continue

        print(f"  段落數: {len(blocks)}")
        translated = translate_srt(
            blocks, args.target_lang, args.source_lang,
            args.provider, api_key, api_base, model,
            args.batch_size, args.delay,
        )
        out_blocks = build_output_blocks(blocks, translated, args.bilingual)

        suffix = f"{fp.stem}.{args.target_lang}.srt"
        if args.bilingual:
            suffix = f"{fp.stem}.bilingual.{args.target_lang}.srt"
        out_path = out_dir / suffix
        out_path.write_text(blocks_to_srt(out_blocks), encoding="utf-8-sig")
        print(f"  ✅ {out_path}\n")

    print("✅ 全部翻譯完成")


if __name__ == "__main__":
    main()
