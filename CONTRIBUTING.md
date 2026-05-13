# Contributing to video-to-srt

## GitHub Token Setup

The repository includes a CI workflow (`.github/workflows/verify.yml`). To push this file, your GitHub token needs the `workflow` scope:

### Using GitHub CLI

```bash
# Check current scopes
gh auth status --show-token

# If "workflow" is missing, create a Personal Access Token (PAT):
# 1. Go to https://github.com/settings/tokens
# 2. Click "Generate new token (classic)"
# 3. Select scopes: `repo` + `workflow`
# 4. Copy the token

# Configure git to use the new token
gh auth login
```

### Pushing with workflow scope

Once your token has the `workflow` scope:

```bash
git push origin master
```

The CI workflow file is staged locally at `.github/workflows/verify.yml`.

## Local Verification

Before pushing, run the local verification script:

```bash
bash scripts/verify_local.sh
```

This checks:
1. Python syntax on all `.py` files
2. Module imports
3. E2E integration tests

## Development Workflow

1. Make changes
2. `bash scripts/verify_local.sh` — verify nothing is broken
3. Add tests for new functionality
4. `python tests/test_e2e.py` — run full test suite
5. Commit and push
