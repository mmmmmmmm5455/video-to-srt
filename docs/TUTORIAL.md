# video-to-srt 使用教程

> 將影片語音自動轉為 SRT 字幕的完整解決方案

## 快速上手

### 安裝

```bash
# 1. 確保有 ffmpeg
winget install Gyan.FFmpeg

# 2. 安裝 Python 套件
pip install faster-whisper

# 3. 轉錄你的第一個影片
python transcribe.py your_video.mp4
```

輸出在 `./output/your_video.srt`。

### 選擇後端

| 後端 | 安裝 | 用法 |
|------|------|------|
| faster-whisper (預設) | `pip install faster-whisper` | 最快、最準 |
| whisper.cpp | 自行編譯 | `--whisper-cpp` |
| ONNX Runtime | `pip install optimum[onnxruntime]` | `--onnx` |

### Web UI

```bash
pip install gradio
python web_ui.py
# 瀏覽器打開 http://localhost:7860
```

### 向量搜尋

```bash
pip install sentence-transformers chromadb
python subtitle_search.py index "*.srt"
python subtitle_search.py search "關鍵字"
```

### 翻譯字幕

```bash
export LLM_API_KEY=sk-your-key
python translate.py input.srt --target-lang en --bilingual
```

### REST API

```bash
pip install fastapi uvicorn
python api.py
# http://localhost:8000/docs
```

### Docker 部署

```bash
# CPU
docker build -t video-to-srt .
docker run -p 7860:7860 video-to-srt

# GPU
docker build -t video-to-srt:cuda -f Dockerfile.cuda .
docker run --gpus all -p 7860:7860 video-to-srt:cuda

# 完整堆疊 (Web + API + Chroma)
docker compose up -d
```

---

## 進階用法

### 批次處理

```bash
python transcribe.py ./videos/ --model small
```

### 監控模式

```bash
python watch_transcribe.py ./watch_dir --proof
```

### 長影片平行處理

```bash
python transcribe.py long_video.mp4 --parallel --chunk-mins 15
```

### 模型量化

```bash
python quantize_model.py --model base --all
```

---

## Bilibili 學習流水線

### 一次性設定

```bash
# 1. 設定 Bilibili Cookie
echo "your_sessdata_here" > ~/.claude/.bilibili-cookie

# 2. 獲取收藏夾列表
python ~/.claude/bilibili-pipeline/scripts/export_inventory.py \
  --media-id YOUR_MEDIA_ID \
  --output ~/ObsidianVault/bilibili-inventory.md

# 3. 執行完整學習流水線
python ~/.claude/bilibili-pipeline/bilibili-learn.py \
  --favorites-media-id YOUR_MEDIA_ID
```

流水線會自動：
1. 讀取 Bilibili 稍後觀看 + 收藏夾列表
2. 下載未處理的影片音頻
3. 轉錄為字幕
4. 儲存結構化筆記到 Obsidian Vault
5. 更新學習索引頁面

---

## 實用技巧

- **混合語言影片**: 使用 `--lang auto` 自動偵測每段語言
- **校對**: `--proof` 自動修正時間重疊、閱讀速度等問題
- **Web UI 編輯器**: 直接在瀏覽器中修改字幕後下載
- **Chroma 自動索引**: Web UI 轉錄完成後自動建立向量索引
- **Bilingual 翻譯**: `--bilingual` 保留原文+翻譯對照
