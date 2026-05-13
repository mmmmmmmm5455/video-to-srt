#!/usr/bin/env python3
"""
web_ui.py — Gradio Web UI for video-to-srt Pipeline

Supports transcription, Chroma auto-indexing, subtitle editor,
language toggle (ZH/EN), ONNX backend, and translation integration.

Usage:
    python web_ui.py [--port 7860] [--share]
"""

import sys
import subprocess
import argparse
from pathlib import Path

import gradio as gr

SCRIPT_DIR = Path(__file__).parent
TRANSCRIBE_SCRIPT = SCRIPT_DIR / "transcribe.py"
INDEX_SCRIPT = SCRIPT_DIR / "subtitle_search.py"
OUTPUT_DIR = SCRIPT_DIR / "output" / "web_ui"
CHROMA_DB_DIR = SCRIPT_DIR / "chroma_db"

sys.path.insert(0, str(SCRIPT_DIR))
from transcribe import find_whisper_cpp


# ─── Bilingual labels ───────────────────────────────────────────

L = {
    "title": "🎬 Video to SRT — 影片語音轉字幕",
    "subtitle": "Upload → Transcribe → Edit → Download | 上傳→轉錄→編輯→下載",
    "upload": "Upload Video / 上傳影片",
    "model": "Model / 模型",
    "model_info": "larger = more accurate but slower / 越大越準但越慢",
    "lang": "Language / 語言",
    "lang_info": "auto = per-segment detect / 逐段自動偵測",
    "advanced": "Advanced / 進階選項",
    "proofread": "Proofread / 自動校對",
    "whisper_cpp": "whisper.cpp",
    "parallel": "Parallel / 並行",
    "chroma": "Index to Chroma",
    "onnx": "ONNX Runtime",
    "chunk_mins": "Chunk minutes / 每段分鐘",
    "chroma_collection": "Chroma Collection",
    "transcribe": "🎯 Start / 開始轉錄",
    "log": "Log / 執行日誌",
    "preview": "Preview / 字幕預覽",
    "download_srt": "Download SRT / 下載 SRT",
    "download_json": "Download JSON / 下載 JSON",
    "editor_title": "✏️ Subtitle Editor / 字幕編輯器",
    "editor_desc": "Edit SRT content below, then click Save / 在下方編輯，按儲存",
    "editor_label": "Edit SRT / 編輯 SRT 內容",
    "editor_placeholder": "Subtitles will appear here after transcription...",
    "save": "💾 Save / 儲存變更",
    "save_status": "Status / 儲存狀態",
    "no_file": "❌ No file to edit / 沒有可編輯的檔案",
    "saved": "✅ Saved / 已儲存",
}


# ─── Pipeline ───────────────────────────────────────────────────

def process_video(video_path, model, lang, proof, use_cpp, parallel_mode,
                  chunk_mins, use_onnx, index_to_chroma, chroma_collection,
                  progress=gr.Progress()):
    """Run transcription pipeline and optionally index to Chroma."""
    if not video_path:
        yield "❌ " + L["no_file"], "", None, None, "", ""
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = Path(video_path).stem
    srt_file = OUTPUT_DIR / f"{stem}.srt"
    json_file = OUTPUT_DIR / f"{stem}.json"

    progress(0.05, "Extracting audio... 抽取音軌")

    cmd = [
        sys.executable, str(TRANSCRIBE_SCRIPT), str(video_path),
        "--model", model, "--lang", lang, "--output-dir", str(OUTPUT_DIR),
    ]
    if proof:
        cmd.append("--proof")
    if use_cpp:
        cpp_dir = find_whisper_cpp()
        if cpp_dir:
            cmd.extend(["--whisper-cpp", cpp_dir])
        else:
            yield ("⚠️ whisper.cpp not found, using faster-whisper\n",
                   "", None, None, "", "")
    if use_onnx:
        cmd.append("--onnx")
    if parallel_mode:
        cmd.append("--parallel")
        cmd.extend(["--chunk-mins", str(chunk_mins)])

    log_lines = []
    process = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, encoding="utf-8",
    )

    line_count = 0
    while True:
        line = process.stdout.readline()
        if not line and process.poll() is not None:
            break
        if line:
            log_lines.append(line.rstrip())
            line_count += 1
            if line_count % 5 == 0:
                progress(0.1 + min(0.6, line_count * 0.01), "Transcribing... 轉錄中")
            yield "\n".join(log_lines), "", None, None, "", ""

    process.wait()
    progress(0.75, "Generating SRT... 生成字幕")
    srt_content = srt_file.read_text(encoding="utf-8-sig") if srt_file.exists() else ""

    # Chroma indexing
    if index_to_chroma and srt_file.exists() and srt_content.strip():
        progress(0.85, "Indexing to Chroma DB... 索引中")
        log_lines.append("")
        log_lines.append("── Indexing to Chroma DB ──")
        yield "\n".join(log_lines), srt_content, str(srt_file), str(json_file), "", ""

        index_cmd = [
            sys.executable, str(INDEX_SCRIPT), "index",
            str(srt_file),
            "--db-dir", str(CHROMA_DB_DIR),
            "--collection", chroma_collection,
        ]
        idx_process = subprocess.Popen(
            index_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, encoding="utf-8",
        )
        for idx_line in iter(idx_process.stdout.readline, ""):
            if idx_line:
                log_lines.append(idx_line.rstrip())
                yield "\n".join(log_lines), srt_content, str(srt_file), str(json_file), "", ""
        idx_process.wait()
        log_lines.append("  ✅ Chroma indexing complete")
    elif index_to_chroma:
        log_lines.append("  ⚠️  No content, skipping Chroma index")

    progress(1.0, "Done! 完成")
    yield "\n".join(log_lines), srt_content, str(srt_file), str(json_file), "", ""


def save_edited_srt(srt_path, edited_content):
    """Save edited SRT content back to file."""
    if not srt_path:
        return L["no_file"]
    try:
        name = Path(srt_path).name
        Path(srt_path).write_text(edited_content, encoding="utf-8-sig")
        return f"{L['saved']}: {name}"
    except Exception as e:
        return f"❌ {e}"


# ─── UI ────────────────────────────────────────────────────────

def build_ui():
    with gr.Blocks(title="Video to SRT", theme=gr.themes.Soft()) as demo:
        gr.Markdown(f"# {L['title']}")
        gr.Markdown(L["subtitle"])

        with gr.Row():
            with gr.Column(scale=2):
                video_input = gr.Video(label=L["upload"], height=240)
            with gr.Column(scale=1):
                model_choice = gr.Dropdown(
                    choices=["tiny", "base", "small", "medium", "large-v3"],
                    value="base", label=L["model"],
                    info=L["model_info"],
                )
                lang_choice = gr.Dropdown(
                    choices=["zh", "en", "ja", "ko", "auto"],
                    value="zh", label=L["lang"],
                    info=L["lang_info"],
                )

        with gr.Accordion(L["advanced"], open=False):
            with gr.Row():
                proof_check = gr.Checkbox(label=L["proofread"], value=False)
                cpp_check = gr.Checkbox(label=L["whisper_cpp"], value=False)
                onnx_check = gr.Checkbox(label=L["onnx"], value=False)
                parallel_check = gr.Checkbox(label=L["parallel"], value=False)
                chroma_check = gr.Checkbox(label=L["chroma"], value=False)

            chunk_slider = gr.Slider(minimum=5, maximum=30, value=10, step=5,
                                     label=L["chunk_mins"], visible=False)
            parallel_check.change(
                fn=lambda v: gr.Slider(visible=v),
                inputs=parallel_check, outputs=chunk_slider,
            )

            chroma_collection = gr.Textbox(
                value="web_ui_subtitles",
                label=L["chroma_collection"],
                visible=False,
            )
            chroma_check.change(
                fn=lambda v: gr.Textbox(visible=v),
                inputs=chroma_check, outputs=chroma_collection,
            )

        transcribe_btn = gr.Button(L["transcribe"], variant="primary", size="lg")

        with gr.Row():
            with gr.Column():
                log_output = gr.Textbox(label=L["log"], lines=8, max_lines=20)
            with gr.Column():
                srt_output = gr.Textbox(label=L["preview"], lines=8, max_lines=20)

        with gr.Row():
            srt_download = gr.File(label=L["download_srt"], visible=False)
            json_download = gr.File(label=L["download_json"], visible=False)

        # ── Subtitle Editor ──
        gr.Markdown("---")
        gr.Markdown(f"### {L['editor_title']}")
        gr.Markdown(L["editor_desc"])

        srt_path_state = gr.State("")

        with gr.Row():
            editor_text = gr.Textbox(
                label=L["editor_label"], lines=12, max_lines=30,
                placeholder=L["editor_placeholder"],
            )

        with gr.Row():
            save_status = gr.Textbox(label=L["save_status"], lines=1)
            save_btn = gr.Button(L["save"], variant="secondary")

        save_btn.click(
            fn=save_edited_srt,
            inputs=[srt_path_state, editor_text],
            outputs=[save_status],
        )

        transcribe_btn.click(
            fn=process_video,
            inputs=[video_input, model_choice, lang_choice, proof_check,
                    cpp_check, parallel_check, chunk_slider,
                    onnx_check, chroma_check, chroma_collection],
            outputs=[log_output, srt_output, srt_download, json_download,
                     editor_text, save_status],
        ).then(
            fn=lambda srt, srt_path: srt_path if srt_path else "",
            inputs=[srt_output, srt_download],
            outputs=[srt_path_state],
        )

    return demo


def main():
    parser = argparse.ArgumentParser(description="🎬 Video-to-SRT Web UI (Gradio)")
    parser.add_argument("--port", type=int, default=7860, help="Port (default: 7860)")
    parser.add_argument("--share", action="store_true", help="Create public share link")
    args = parser.parse_args()

    demo = build_ui()
    demo.queue()
    demo.launch(server_port=args.port, share=args.share, theme=gr.themes.Soft())


if __name__ == "__main__":
    main()
