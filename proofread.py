#!/usr/bin/env python3
"""
subtitle-proof: SRT 字幕校對器
SPEC v2.0 — Phase 3 Subtitle Proofreading

Usage:
    python proofread.py input.srt
    python proofread.py input.srt --fix         # 自動修正嚴重問題
    python proofread.py input.srt --output out.srt
    python proofread.py input.srt --report report.md
"""

import sys
import re
import os
from pathlib import Path


# ─── SRT Parsing ────────────────────────────────────────────────────

SRT_TIMESTAMP_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})"
)


def parse_timestamp(ts):
    """Parse SRT timestamp 'HH:MM:SS,mmm' to seconds."""
    m = re.match(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})", ts)
    if not m:
        return 0
    h, mi, s, ms = int(m[1]), int(m[2]), int(m[3]), int(m[4])
    return h * 3600 + mi * 60 + s + ms / 1000


def fmt_timestamp(seconds):
    """Seconds to SRT timestamp."""
    if seconds < 0:
        seconds = 0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(content):
    """Parse SRT content into list of blocks."""
    blocks = []
    current = {}
    lines = content.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()

        # Match index number
        if line.isdigit():
            current = {"index": int(line), "index_line": i + 1, "lines": []}
            # Next line should be timestamp
            if i + 1 < len(lines):
                ts_match = SRT_TIMESTAMP_RE.match(lines[i + 1].strip())
                if ts_match:
                    current["start_raw"] = f"{ts_match[1]}:{ts_match[2]}:{ts_match[3]},{ts_match[4]}"
                    current["end_raw"] = f"{ts_match[5]}:{ts_match[6]}:{ts_match[7]},{ts_match[8]}"
                    current["start"] = parse_timestamp(current["start_raw"])
                    current["end"] = parse_timestamp(current["end_raw"])
                    i += 2
                    # Collect text lines
                    text_lines = []
                    while i < len(lines) and lines[i].strip():
                        text_lines.append(lines[i].strip())
                        i += 1
                    current["text"] = " ".join(text_lines)
                    blocks.append(current)
        i += 1
    return blocks


def blocks_to_srt(blocks):
    """Convert blocks back to SRT format."""
    lines = []
    for block in blocks:
        lines.append(str(block.get("index", 1)))
        start = block.get("start_raw", fmt_timestamp(block.get("start", 0)))
        end = block.get("end_raw", fmt_timestamp(block.get("end", 0)))
        lines.append(f"{start} --> {end}")
        lines.append(block.get("text", ""))
        lines.append("")
    return "\n".join(lines)


# ─── Checks ─────────────────────────────────────────────────────────

COMMON_TYPOS = {
    "的在": "地在",
    "應为": "应为",
    "因该": "应该",
    "以经": "已经",
    "那里": "哪里",
    "不由得的": "不由得地",
    "做的": "做得",
    "說的": "說得",
    "的到": "得到",
    "的卻": "得卻",
    "的而": "得而",
}


def check_overlap(blocks):
    """Check for overlapping timestamps between consecutive blocks."""
    issues = []
    for i in range(1, len(blocks)):
        prev = blocks[i - 1]
        curr = blocks[i]
        if curr["start"] < prev["end"]:
            overlap = prev["end"] - curr["start"]
            issues.append({
                "type": "critical",
                "block_index": i,
                "index_line": curr["index_line"],
                "message": (
                    f"時間重疊: #{curr['index']} 開始 ({curr['start_raw']}) "
                    f"早於 #{prev['index']} 結束 ({prev['end_raw']}) "
                    f"(重疊 {overlap:.1f}s)"
                ),
                "auto_fix": True,
            })
    return issues


def check_reading_speed(blocks, max_speed=20):
    """Check if reading speed exceeds max chars per second."""
    issues = []
    for block in blocks:
        duration = block["end"] - block["start"]
        if duration <= 0:
            continue
        speed = len(block["text"]) / duration
        if speed > max_speed:
            issues.append({
                "type": "warning",
                "block_index": block.get("index", 0),
                "index_line": block["index_line"],
                "message": (
                    f"閱讀速度過快: #{block['index']} "
                    f"{speed:.0f} 字/秒 (上限 {max_speed}) — "
                    f"\"{block['text'][:30]}...\""
                ),
                "auto_fix": False,
            })
    return issues


def check_gaps(blocks, max_gap=3.0):
    """Check for suspicious gaps between blocks."""
    issues = []
    for i in range(1, len(blocks)):
        prev = blocks[i - 1]
        curr = blocks[i]
        gap = curr["start"] - prev["end"]
        if gap > max_gap:
            issues.append({
                "type": "warning",
                "block_index": i,
                "index_line": curr["index_line"],
                "message": (
                    f"可能的漏句: #{prev['index']}→#{curr['index']} "
                    f"間隔 {gap:.1f}s (上限 {max_gap}s)"
                ),
                "auto_fix": False,
            })
    return issues


def check_typos(blocks):
    """Check for common Chinese typos."""
    issues = []
    for block in blocks:
        for wrong, correct in COMMON_TYPOS.items():
            if wrong in block["text"]:
                issues.append({
                    "type": "warning",
                    "block_index": block.get("index", 0),
                    "index_line": block["index_line"],
                    "message": (
                        f"疑似錯字: #{block['index']} "
                        f"「{wrong}」→「{correct}」"
                    ),
                    "auto_fix": True,
                })
    return issues


def check_duration_bounds(blocks, min_duration=0.5, max_duration=7.0):
    """Check for too short or too long subtitle durations."""
    issues = []
    for block in blocks:
        duration = block["end"] - block["start"]
        if duration > 0 and duration < min_duration:
            issues.append({
                "type": "warning",
                "block_index": block.get("index", 0),
                "index_line": block["index_line"],
                "message": (
                    f"時間太短: #{block['index']} "
                    f"{duration:.1f}s (下限 {min_duration}s)"
                ),
                "auto_fix": True,
            })
        elif duration > max_duration:
            issues.append({
                "type": "warning",
                "block_index": block.get("index", 0),
                "index_line": block["index_line"],
                "message": (
                    f"時間太長: #{block['index']} "
                    f"{duration:.1f}s (上限 {max_duration}s)"
                ),
                "auto_fix": False,
            })
    return issues


# ─── Auto-fix ───────────────────────────────────────────────────────

def auto_fix(blocks, issues):
    """Apply auto-fixable corrections to blocks."""
    modified = False

    # Fix overlaps: adjust start time to previous end time
    for issue in issues:
        if issue["auto_fix"] and issue["type"] == "critical":
            idx = issue["block_index"]
            if idx > 0 and idx < len(blocks):
                blocks[idx]["start"] = blocks[idx - 1]["end"]
                blocks[idx]["start_raw"] = fmt_timestamp(blocks[idx]["start"])
                modified = True

    # Reindex
    for i, block in enumerate(blocks, 1):
        block["index"] = i

    return modified


# ─── Report ─────────────────────────────────────────────────────────

def generate_report(filepath, issues, stats):
    """Generate a markdown proofreading report."""
    filename = Path(filepath).name
    report = [f"## 字幕校對報告: {filename}\n"]

    critical = [i for i in issues if i["type"] == "critical"]
    warnings = [i for i in issues if i["type"] == "warning"]

    if critical:
        report.append("### 🔴 嚴重問題 (必須修正)")
        for issue in critical:
            fix_mark = "✅ 已自動修正" if issue.get("auto_fix") else "❌ 需要手動修正"
            report.append(f"- L{issue['index_line']} | {fix_mark}")
            report.append(f"  {issue['message']}")
        report.append("")

    if warnings:
        report.append("### 🟡 警告")
        for issue in warnings:
            report.append(f"- L{issue['index_line']} | {issue['message']}")
        report.append("")

    report.append("### 📊 統計")
    report.append(f"- 總字幕數: {stats['total_blocks']}")
    report.append(f"- 嚴重問題: {len(critical)}")
    report.append(f"- 警告: {len(warnings)}")

    if stats.get("auto_fixes_applied", 0) > 0:
        report.append(f"- 自動修正: {stats['auto_fixes_applied']} 項")
        report.append(f"- 建議手動修正: {stats.get('manual_fixes_needed', 0)} 項")

    return "\n".join(report)


# ─── Main ───────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    filepath = sys.argv[1]
    fix_mode = "--fix" in sys.argv
    output_path = None
    report_path = None

    # Parse optional args
    for i, arg in enumerate(sys.argv[2:], 2):
        if arg == "--output" and i + 1 < len(sys.argv):
            output_path = sys.argv[i + 1]
        elif arg == "--report" and i + 1 < len(sys.argv):
            report_path = sys.argv[i + 1]

    if not os.path.exists(filepath):
        print(f"❌ 找不到檔案: {filepath}")
        sys.exit(1)

    content = Path(filepath).read_text(encoding="utf-8-sig")
    blocks = parse_srt(content)

    if not blocks:
        print("❌ 無法解析 SRT 檔案（可能是空檔案或格式錯誤）")
        sys.exit(1)

    print(f"\n📋 校對: {Path(filepath).name}")
    print(f"   字幕區塊: {len(blocks)}")

    # Run all checks
    all_issues = []
    all_issues.extend(check_overlap(blocks))
    all_issues.extend(check_reading_speed(blocks))
    all_issues.extend(check_gaps(blocks))
    all_issues.extend(check_typos(blocks))
    all_issues.extend(check_duration_bounds(blocks))

    # Auto-fix
    auto_fixes = 0
    if fix_mode:
        modified = auto_fix(blocks, all_issues)
        if modified:
            # Count how many critical overlaps got fixed
            auto_fixes = sum(
                1 for i in all_issues
                if i["auto_fix"] and i["type"] == "critical"
            )
            print(f"   ✅ 自動修正: {auto_fixes} 項")

    # Generate stats
    manual_needed = sum(
        1 for i in all_issues
        if not i.get("auto_fix") or i["type"] != "critical"
    )
    stats = {
        "total_blocks": len(blocks),
        "auto_fixes_applied": auto_fixes,
        "manual_fixes_needed": manual_needed,
    }

    # Generate and print report
    report = generate_report(filepath, all_issues, stats)
    print(f"\n{report}")

    # Save fixed SRT if requested
    if fix_mode and auto_fixes > 0:
        output = output_path or filepath
        srt_content = blocks_to_srt(blocks)
        Path(output).write_text(srt_content, encoding="utf-8-sig")
        print(f"\n   💾 已修正 SRT: {output}")

    # Save report
    report_out = report_path or Path(filepath).with_suffix(".report.md")
    Path(report_out).write_text(report, encoding="utf-8")
    print(f"\n   📄 校對報告: {report_out}")

    # Exit with code if critical issues remain
    critical_remaining = sum(
        1 for i in all_issues
        if i["type"] == "critical" and not i.get("auto_fix")
    )
    if fix_mode and auto_fixes > 0:
        critical_remaining = sum(
            1 for i in all_issues
            if i["type"] == "critical" and not i.get("auto_fix")
        )

    return 0 if (fix_mode and auto_fixes > 0) else 1


if __name__ == "__main__":
    sys.exit(main())
