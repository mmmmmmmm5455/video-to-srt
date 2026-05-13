#!/usr/bin/env python3
"""
watch_transcribe: 監控目錄，自動將新影片轉為 SRT 字幕

Usage:
    python watch_transcribe.py ./watch_dir [--model base] [--lang zh] [--output-dir ./output]
    python watch_transcribe.py ./watch_dir --proof
"""

import sys
import os
import time
import argparse
from pathlib import Path

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
except ImportError:
    print("❌ watchdog not installed. Run: pip install watchdog")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))
from transcribe import run_pipeline, SUPPORTED_FORMATS, expand_inputs


class VideoHandler(FileSystemEventHandler):
    """Watchdog handler: process new video files on creation/move."""
    PROCESSING_DELAY = 3  # seconds to wait for file to finish writing

    def __init__(self, pipeline_args, processed_log=None):
        self.pipeline_args = pipeline_args
        self.processed_log = processed_log or set()
        self.pending = {}

    def on_created(self, event):
        self._handle(event)

    def on_moved(self, event):
        if not event.dest_path:
            return
        self._handle_file(event.dest_path)

    def _handle(self, event):
        if event.is_directory:
            return
        self._handle_file(event.src_path)

    def _handle_file(self, path):
        ext = Path(path).suffix.lower()
        if ext not in SUPPORTED_FORMATS:
            return
        if path in self.processed_log:
            return

        # Debounce: wait for file to finish copying
        self.pending[path] = time.time()
        time.sleep(self.PROCESSING_DELAY)

        # Check file is stable (size not changing)
        try:
            size1 = os.path.getsize(path)
            time.sleep(1)
            size2 = os.path.getsize(path)
            if size1 != size2:
                return  # still being written, skip this attempt
        except OSError:
            return

        if path in self.processed_log:
            return
        self.processed_log.add(path)

        print(f"\n📺 偵測到新影片: {Path(path).name}")
        try:
            self.pipeline_args.input = path
            run_pipeline(self.pipeline_args)
        except Exception as e:
            print(f"  ❌ 處理失敗: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="👀 監控目錄，自動轉錄新影片為字幕",
    )
    parser.add_argument("watch_dir", help="要監控的目錄")
    parser.add_argument("--model", default="base",
                        choices=["tiny", "base", "small", "medium", "large-v3"])
    parser.add_argument("--lang", default="zh")
    parser.add_argument("--output-dir", default=None,
                        help="輸出目錄（預設: 監控目錄下的 _subtitles）")
    parser.add_argument("--proof", action="store_true",
                        help="自動校對字幕")
    parser.add_argument("--parallel", action="store_true",
                        help="長影片並行處理")
    parser.add_argument("--chunk-mins", type=int, default=10)

    args = parser.parse_args()
    watch_dir = Path(args.watch_dir).resolve()
    if not watch_dir.is_dir():
        print(f"❌ 錯誤: {watch_dir} 不是有效目錄")
        sys.exit(1)

    if args.output_dir is None:
        args.output_dir = str(watch_dir / "_subtitles")

    print(f"👀 監控目錄: {watch_dir}")
    print(f"   模型: {args.model}, 語言: {args.lang}")
    print(f"   輸出目錄: {args.output_dir}")
    print(f"   按 Ctrl+C 停止\n")

    # Process existing files first
    print("── 處理現有檔案 ──")
    files = expand_inputs(str(watch_dir))
    processed = set()
    for f in files:
        processed.add(str(f))
        print(f"\n📺 {f.name}")
        try:
            args.input = str(f)
            run_pipeline(args)
        except Exception as e:
            print(f"  ❌ {e}")

    # Start watching
    print("\n── 開始監控（等待新檔案...） ──")
    event_handler = VideoHandler(args, processed_log=processed)
    observer = Observer()
    observer.schedule(event_handler, str(watch_dir), recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
        print("\n👋 監控結束")
    observer.join()


if __name__ == "__main__":
    main()
