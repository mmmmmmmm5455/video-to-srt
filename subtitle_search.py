#!/usr/bin/env python3
"""
subtitle_search: 將 SRT 字幕索引到 Chroma 向量資料庫並提供語意搜尋

Usage:
    # 索引 SRT 檔案
    python subtitle_search.py index ./output/*.srt [--db-dir ./chroma_db]

    # 搜尋字幕
    python subtitle_search.py search "關鍵字" [--db-dir ./chroma_db] [--top-k 5]

    # 列出已索引檔案
    python subtitle_search.py list [--db-dir ./chroma_db]
"""

import sys
import argparse
import re
from pathlib import Path

try:
    import chromadb
    from sentence_transformers import SentenceTransformer
except ImportError:
    print("❌ 缺少依賴: pip install chromadb sentence-transformers")
    sys.exit(1)


CHUNK_SIZE = 3  # merge N subtitle blocks into one search chunk


def parse_srt(filepath):
    """Parse SRT file into blocks with metadata."""
    content = Path(filepath).read_text(encoding="utf-8-sig")
    blocks = []
    ts_pattern = r"(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})"

    lines = content.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.isdigit():
            ts_match = re.search(ts_pattern, lines[i + 1].strip()) if i + 1 < len(lines) else None
            if ts_match:
                start, end = ts_match.groups()
                i += 2
                text_lines = []
                while i < len(lines) and lines[i].strip():
                    text_lines.append(lines[i].strip())
                    i += 1
                text = " ".join(text_lines)
                if text.strip():
                    blocks.append({
                        "start": start,
                        "end": end,
                        "text": text,
                    })
        i += 1
    return blocks


def chunk_blocks(blocks, chunk_size=CHUNK_SIZE):
    """Merge consecutive blocks into search chunks."""
    chunks = []
    for i in range(0, len(blocks), chunk_size):
        group = blocks[i:i + chunk_size]
        text = " ".join(b["text"] for b in group)
        chunks.append({
            "text": text,
            "start": group[0]["start"],
            "end": group[-1]["end"],
        })
    return chunks


def get_or_create_collection(client, name="subtitles"):
    """Get or create a Chroma collection."""
    try:
        return client.get_collection(name)
    except Exception:
        return client.create_collection(name)


def cmd_index(args):
    """Index SRT files into Chroma."""
    src_patterns = args.input
    db_dir = Path(args.db_dir)
    db_dir.mkdir(parents=True, exist_ok=True)

    print(f"  Loading embedding model (BAAI/bge-small-zh-v1.5)...")
    embedder = SentenceTransformer("BAAI/bge-small-zh-v1.5", device="cpu")

    print(f"  Connecting to Chroma DB: {db_dir}")
    client = chromadb.PersistentClient(path=str(db_dir))
    collection = get_or_create_collection(client, args.collection)

    # Expand input patterns (absolute paths, globs, or direct files)
    srt_files = []
    for p in src_patterns:
        pp = Path(p)
        if pp.exists():
            srt_files.append(pp)
        elif "*" in p or "?" in p:
            import glob as gmod
            srt_files.extend(sorted(Path(f) for f in gmod.glob(p)))
        else:
            print(f"  ⚠️  找不到: {p}")

    if not srt_files:
        print(f"  ❌ 找不到符合的 SRT 檔案")
        return

    total_chunks = 0
    for fp in srt_files:
        blocks = parse_srt(str(fp))
        if not blocks:
            print(f"  ⚠️  跳過 {fp.name}: 無字幕內容")
            continue
        chunks = chunk_blocks(blocks)
        stem = fp.stem

        documents = []
        metadatas = []
        ids = []
        for ci, chunk in enumerate(chunks):
            documents.append(chunk["text"])
            metadatas.append({
                "source": fp.name,
                "start": chunk["start"],
                "end": chunk["end"],
            })
            ids.append(f"{stem}_{ci:04d}")

        embeddings = embedder.encode(documents).tolist()
        collection.add(embeddings=embeddings, documents=documents, metadatas=metadatas, ids=ids)
        total_chunks += len(chunks)
        print(f"  ✓ {fp.name}: {len(blocks)} 字幕 → {len(chunks)} 區塊")

    print(f"\n  ✅ 完成: {len(srt_files)} 檔案, {total_chunks} 區塊已索引")


def cmd_search(args):
    """Search Chroma for matching subtitles."""
    db_dir = Path(args.db_dir)
    if not db_dir.exists():
        print(f"❌ 資料庫不存在: {db_dir}")
        print("   請先執行 index 子命令")
        return

    print(f"  Loading embedding model...")
    embedder = SentenceTransformer("BAAI/bge-small-zh-v1.5", device="cpu")

    client = chromadb.PersistentClient(path=str(db_dir))
    try:
        collection = client.get_collection(args.collection)
    except Exception:
        print(f"❌ Collection '{args.collection}' 不存在")
        return

    query_embedding = embedder.encode(args.query).tolist()
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=args.top_k,
    )

    if not results["ids"][0]:
        print("  ❌ 無匹配結果")
        return

    print(f"\n🔍 搜尋: \"{args.query}\"")
    print(f"{'='*60}")
    for i in range(len(results["ids"][0])):
        doc = results["documents"][0][i]
        meta = results["metadatas"][0][i]
        dist = results["distances"][0][i] if results.get("distances") else 0
        # Cosine distance range is [0, 2]; normalize to [0, 1]
        score = max(0.0, min(1.0, 1.0 - dist / 2.0))
        print(f"\n  [{i+1}] {meta['source']}  {meta['start']} → {meta['end']}")
        print(f"      相關度: {score:.2f}")
        print(f"      {doc[:200]}{'...' if len(doc) > 200 else ''}")


def cmd_list(args):
    """List indexed files and counts."""
    db_dir = Path(args.db_dir)
    if not db_dir.exists():
        print(f"❌ 資料庫不存在: {db_dir}")
        return

    client = chromadb.PersistentClient(path=str(db_dir))
    try:
        collection = client.get_collection(args.collection)
    except Exception:
        print(f"❌ Collection '{args.collection}' 不存在")
        return

    all_data = collection.get()
    count = len(all_data["ids"])
    sources = set(m["source"] for m in all_data["metadatas"])

    print(f"\n📊 Collection: {args.collection}")
    print(f"   區塊總數: {count}")
    print(f"   來源檔案 ({len(sources)}):")
    for s in sorted(sources):
        n = sum(1 for m in all_data["metadatas"] if m["source"] == s)
        print(f"     - {s}: {n} 區塊")


def main():
    parser = argparse.ArgumentParser(
        description="🔍 字幕向量搜尋引擎 — SRT → Chroma DB → 語意搜尋",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # Shared arguments helper
    def add_shared(p):
        p.add_argument("--db-dir", default="./chroma_db",
                       help="Chroma DB 儲存目錄")
        p.add_argument("--collection", default="subtitles",
                       help="Chroma collection 名稱")

    # index
    ix = subparsers.add_parser("index", help="索引 SRT 檔案")
    add_shared(ix)
    ix.add_argument("input", nargs="+", help="SRT 檔案路徑或 glob 模式")

    # search
    sx = subparsers.add_parser("search", help="搜尋字幕")
    add_shared(sx)
    sx.add_argument("query", help="搜尋關鍵字")
    sx.add_argument("--top-k", type=int, default=5, help="返回筆數")

    # list
    lx = subparsers.add_parser("list", help="列出已索引檔案")
    add_shared(lx)

    args = parser.parse_args()

    if args.command == "index":
        cmd_index(args)
    elif args.command == "search":
        cmd_search(args)
    elif args.command == "list":
        cmd_list(args)


if __name__ == "__main__":
    main()
