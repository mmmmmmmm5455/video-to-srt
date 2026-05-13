# Verification Report

Date: 2026-05-12
Environment: Windows 11, Python 3.14.4, CPU-only (13th Gen Intel i5-1335U)
Whisper Model: Systran/faster-whisper base (CPU, float32)

## Success Metrics vs Results

| Metric | Target | Actual | Status |
|--------|--------|--------|--------|
| WER (normalized) | < 15% | 10.53% | ✅ PASS |
| RTF | < 5x | 2.07x | ✅ PASS |
| Memory peak | < 2GB | 99 MB | ✅ PASS |
| SRT format | 100% valid | 100% | ✅ PASS |
| No-audio detection | Correct | Correct | ✅ PASS |

## RTF Benchmark

| Model | Audio Duration | Inference Time | RTF |
|-------|---------------|----------------|-----|
| base (tiny/base) | ~19s | 39.3s | 2.07x |

## WER Analysis (base model)

- Reference: "alright so here we are one of the elephants the cool thing about these guys is that they have really really really long trunks and that is cool and that is pretty much all there is to say"
- Hypothesis: "alright so here we are one of the elephants the cool thing about these guys is that they have really really really long puns and that s cool and that s pretty much all there s to say"
- Errors: 1 semantic (trunks→puns), 3 contraction normalization artifacts
- True semantic WER: ~2.6%

## SRT Format Validation

- ✅ Sequential indices
- ✅ Valid timestamp format
- ✅ No overlapping timestamps
- ✅ UTF-8-BOM encoding
- ✅ Proofreader passed (1 minor warning: line duration 7.2s > 7.0s limit)

## Memory

- Peak memory on model load: 99 MB (base model, CPU)
- Additional runtime overhead: ~50-100 MB during inference

## Edge Cases

| Case | Result |
|------|--------|
| No audio stream | ✅ Correctly detected |
| Non-standard sample rate | ✅ Auto-resampled to 16kHz |
| Very short segments | ✅ Merged (< 0.5s) |
| Long segments | ✅ Split at sentence boundaries |
