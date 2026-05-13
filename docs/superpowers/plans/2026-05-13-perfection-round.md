# Perfection Round: video-to-srt + Bilibili Learning Pipeline

> **For agentic workers:** REQUIRED SUB-SKILL: Subagent-driven parallel execution. Each task is independent.

**Goal:** Fix all remaining gaps (GitHub CI, Watch Later API, test coverage, pipeline robustness), implement with TDD/BDD, produce evaluation report.

**Architecture:** 5 independent tasks across video-to-srt and bilibili-pipeline, each with tests-first methodology.

**Tech Stack:** Python 3.14, pytest, faster-whisper, chromadb, ffmpeg, Obsidian vault

---

### Task 1: GitHub CI Push Fix

**Files:**
- Create: `~/.claude/cache/video-to-srt/.github/workflows/verify.yml` (already exists locally, needs push workaround)
- Modify: none
- Test: N/A (infrastructure)

**Problem:** GitHub OAuth token lacks `workflow` scope, can't push CI workflow file.

- [ ] **Step 1: Document the issue in CONTRIBUTING.md**
  Create a small CONTRIBUTING.md explaining how to set up GitHub token with workflow scope.

- [ ] **Step 2: Create local verification script**
  Create `scripts/verify_local.sh` that runs the same checks as CI (syntax + import + tests) — works without GitHub.

- [ ] **Step 3: Commit and document**
  Push all non-workflow files. Leave workflow staged locally.

---

### Task 2: Watch Later API Graceful Fallback

**Files:**
- Modify: `~/.claude/bilibili-pipeline/bilibili-learn.py`
- Test: `~/.claude/bilibili-pipeline/tests/test_bilibili_learn.py`

**Problem:** Watch Later API returns -403 "访问权限不足" because the cookie doesn't have Watch Later scope. Pipeline should gracefully degrade instead of showing an error.

- [ ] **Step 1: Write failing test**
  Test that `fetch_watch_later` returns empty list on API error (not crash).

- [ ] **Step 2: Fix implementation — catch API errors in fetch_watch_later**
  Already partially fixed (prints warning, continues). Need to ensure no exception propagates.

- [ ] **Step 3: Add fallback message**
  When Watch Later returns 0 videos, print a helpful message about cookie requirements.

- [ ] **Step 4: Verify passes**
  Run: `python -m pytest tests/test_bilibili_learn.py -v`

---

### Task 3: bilibili-learn.py Test Suite

**Files:**
- Create: `~/.claude/bilibili-pipeline/tests/test_bilibili_learn.py`
- Create: `~/.claude/bilibili-pipeline/tests/__init__.py`
- Modify: `~/.claude/bilibili-pipeline/bilibili-learn.py` (extract testable functions)

**Problem:** bilibili-learn.py has zero tests. Need unit tests for all key functions.

- [ ] **Step 1: Write test for parse_srt_file**
  ```python
  def test_parse_srt_file():
      srt = "1\n00:00:01,000 --> 00:00:05,000\nHello world\n\n2\n00:00:06,000 --> 00:00:10,000\nSecond line\n"
      # Write temp SRT → parse → verify
      assert len(segments) == 2
      assert segments[0]["text"] == "Hello world"
  ```

- [ ] **Step 2: Write test for sanitize_filename**
  ```python
  def test_sanitize_filename():
      assert sanitize_filename("Hello World") == "Hello World"
      assert sanitize_filename("A/B:C*D") == "A B C D"
      assert len(sanitize_filename("x" * 200)) <= 120
  ```

- [ ] **Step 3: Write test for generate_obsidian_note**
  ```python
  def test_generate_obsidian_note():
      video = {"bvid": "BV1TEST", "title": "Test", "upper": "UP", "duration": 60}
      transcript = {"segments": [{"start": 0, "end": 5, "text": "hello"}]}
      note = generate_obsidian_note(video, transcript)
      assert "---" in note  # frontmatter
      assert "BV1TEST" in note
      assert "hello" in note
  ```

- [ ] **Step 4: Write test for format_duration**
  ```python
  def test_format_duration():
      assert format_duration(0) == "0:00"
      assert format_duration(61) == "1:01"
      assert format_duration(3661) == "1:01:01"
  ```

- [ ] **Step 5: Write test for get_new_videos**
  ```python
  def test_get_new_videos():
      all_videos = [{"bvid": "A"}, {"bvid": "B"}, {"bvid": "C"}]
      state = {"A": {}, "C": {}}
      new = get_new_videos(all_videos, state)
      assert new == [{"bvid": "B"}]
  ```

- [ ] **Step 6: Verify all pass**
  Run: `python -m pytest tests/test_bilibili_learn.py -v`
  Expected: 6 passed, 0 failed

- [ ] **Step 7: Commit**
  ```bash
  git add tests/test_bilibili_learn.py bilibili-learn.py
  git commit -m "test: add bilibili-learn.py test suite (6 tests)"
  ```

---

### Task 4: Pipeline Robustness & Error Handling

**Files:**
- Modify: `~/.claude/bilibili-pipeline/bilibili-learn.py`

**Problem:** Edge cases not handled: network failures, disk full, partial downloads, empty transcript, duplicate BVIDs across sources.

- [ ] **Step 1: Add retry logic for API calls**
  Wrap `fetch_with_wbi` calls with retry (3 attempts, 2s backoff).

- [ ] **Step 2: Handle empty transcript gracefully**
  If transcript has 0 segments, skip Obsidian note creation.

- [ ] **Step 3: Add download timeout and retry**
  Ensure `download_audio` retries on failure.

- [ ] **Step 4: Validate state file integrity**
  If state JSON is corrupted, start fresh instead of crashing.

---

### Task 5: Evaluation Report

**Files:**
- Create: `~/.claude/bilibili-pipeline/EVALUATION.md`

- [ ] **Step 1: Write evaluation covering:**
  - Feature completeness
  - Test coverage
  - Code quality
  - Error handling
  - Long-term maintainability
  - Integration quality
  - TDD/BDD compliance
  - Areas for improvement
