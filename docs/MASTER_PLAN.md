# Master Plan: video-to-srt 全面進化

## 價值評估 → 實施順序

| # | 功能 | 價值 | 難度 | 實施策略 |
|---|------|------|------|----------|
| 1 | 模型基準測試 | ⭐⭐⭐ 知道準確率/速度權衡 | ★☆☆ 30min | 自動 benchmark 腳本 |
| 2 | Batch 批次模式 | ⭐⭐⭐ 大量處理必備 | ★☆☆ 30min | glob + 目錄遍歷 |
| 3 | 混合語言自動偵測 | ⭐⭐ 多語言場景有用 | ★☆☆ 15min | faster-whisper language=None |
| 4 | Watch 監控模式 | ⭐⭐⭐ 自動化流水線 | ★★☆ 45min | watchdog + queue |
| 5 | bilibili-pipeline 整合 | ⭐⭐⭐ 接進現有流程 | ★☆☆ 20min | 替換 inline 轉錄 |
| 6 | Chroma 向量搜尋 | ⭐⭐⭐ 字幕知識庫 | ★★☆ 1h | 通用 index + search CLI |
| 7 | whisper.cpp 編譯 | ⭐⭐⭐⭐ CPU 快 2-4x | ★★★ 1.5h | CMake + MinGW64 |
| — | 說話者辨識 | ⭐ CPU-only 不實用 | ★★★★★ | ❌ 跳過（需 GPU） |

## 實施順序

批次處理 (P2+P3+P4) → 整合 (P5+P6) → 編譯 (P7)

## 品質標準

- TDD: 每個新功能先寫測試
- Exit code 規範: 0=成功, 1=輸入錯誤, 2=處理錯誤, 3=推理錯誤, 4=輸出錯誤
- 向後兼容: 所有現有 CLI 參數不變
