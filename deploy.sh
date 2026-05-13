#!/usr/bin/env bash
# deploy.sh — Build & push video-to-srt Docker images
# Usage:
#   ./deploy.sh                    # Build images locally
#   ./deploy.sh push               # Build + push to registry
#   ./deploy.sh push ghcr.io/user  # Push to custom registry

set -euo pipefail

IMAGE_NAME="video-to-srt"
TAG="${TAG:-latest}"
REGISTRY="${1:-}"

echo "==> Building ${IMAGE_NAME}:${TAG}"
docker build -t "${IMAGE_NAME}:${TAG}" -f Dockerfile .

if [[ -f Dockerfile.cuda ]]; then
    echo "==> Building ${IMAGE_NAME}:${TAG}-cuda"
    docker build -t "${IMAGE_NAME}:${TAG}-cuda" -f Dockerfile.cuda .
fi

if [[ "${2:-}" == "push" || "${1:-}" == "push" ]]; then
    if [[ -z "$REGISTRY" || "$REGISTRY" == "push" ]]; then
        echo "Usage: ./deploy.sh push <registry-url>"
        exit 1
    fi
    echo "==> Pushing to ${REGISTRY}/${IMAGE_NAME}:${TAG}"
    docker tag "${IMAGE_NAME}:${TAG}" "${REGISTRY}/${IMAGE_NAME}:${TAG}"
    docker push "${REGISTRY}/${IMAGE_NAME}:${TAG}"

    if docker images | grep -q "${IMAGE_NAME}:${TAG}-cuda"; then
        docker tag "${IMAGE_NAME}:${TAG}-cuda" "${REGISTRY}/${IMAGE_NAME}:${TAG}-cuda"
        docker push "${REGISTRY}/${IMAGE_NAME}:${TAG}-cuda"
    fi
    echo "==> Done"
fi

echo ""
echo "Run locally:"
echo "  docker compose up -d"
echo "  docker run -p 7860:7860 ${IMAGE_NAME}:${TAG}"
