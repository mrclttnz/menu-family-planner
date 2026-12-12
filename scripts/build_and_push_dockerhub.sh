#!/usr/bin/env bash
# ==============================================================================
# Helper Script: Build and Push the Menu Design images to Docker Hub
#   - <user>/menu-design-app:<tag>           (application, built from .)
#   - <user>/menu-design-db-utilities:<tag>  (backup/service container, built from ./db-utilities)
#
# Usage:
#   ./scripts/build_and_push_dockerhub.sh <your-dockerhub-username> [tag] [--no-latest]
#
# When <tag> is not "latest", the same build is also pushed as "latest", so the new
# version becomes the latest one. Pass --no-latest to push only <tag> (e.g. a
# release candidate, or a rebuild of an old version).
#
# Examples:
#   ./scripts/build_and_push_dockerhub.sh myuser                    # :latest
#   ./scripts/build_and_push_dockerhub.sh myuser 2.3.1              # :2.3.1 and :latest
#   ./scripts/build_and_push_dockerhub.sh myuser 2.3.1 --no-latest  # :2.3.1 only
# ==============================================================================

set -euo pipefail

usage() {
  echo "Usage: $0 <your-dockerhub-username> [tag] [--no-latest]"
  echo "Example: $0 myuser 2.3.1            (pushes :2.3.1 and :latest)"
  echo "         $0 myuser 2.3.1 --no-latest (pushes :2.3.1 only)"
}

PUSH_LATEST=1
POSITIONAL=()
for arg in "$@"; do
  case "$arg" in
    --no-latest) PUSH_LATEST=0 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "❌ Error: unknown option: $arg"; usage; exit 1 ;;
    *) POSITIONAL+=("$arg") ;;
  esac
done

if [[ ${#POSITIONAL[@]} -gt 2 ]]; then
  echo "❌ Error: too many arguments."
  usage
  exit 1
fi

DOCKERHUB_USER="${POSITIONAL[0]:-}"
TAG="${POSITIONAL[1]:-latest}"

if [[ -z "$DOCKERHUB_USER" ]]; then
  echo "❌ Error: Docker Hub username is required."
  usage
  exit 1
fi

# The extra "latest" tag only makes sense for a tag other than "latest".
ALSO_LATEST=0
if [[ "$TAG" != "latest" && "$PUSH_LATEST" -eq 1 ]]; then
  ALSO_LATEST=1
fi

IMAGE_NAME="${DOCKERHUB_USER}/menu-design-app:${TAG}"
UTILITIES_IMAGE_NAME="${DOCKERHUB_USER}/menu-design-db-utilities:${TAG}"
LATEST_IMAGE_NAME="${DOCKERHUB_USER}/menu-design-app:latest"
LATEST_UTILITIES_IMAGE_NAME="${DOCKERHUB_USER}/menu-design-db-utilities:latest"

echo "=========================================================="
echo " Building & Pushing Menu Design to Docker Hub"
echo " Image: $IMAGE_NAME"
echo " Image: $UTILITIES_IMAGE_NAME"
if [[ "$ALSO_LATEST" -eq 1 ]]; then
  echo " Also tagged: ${LATEST_IMAGE_NAME}, ${LATEST_UTILITIES_IMAGE_NAME}"
else
  echo " Not pushed as latest (tag is \"latest\" or --no-latest given)"
fi
echo "=========================================================="

# Check if logged in to Docker Hub
echo "Verifying Docker Hub login..."
docker info | grep -q "Username" || {
  echo "ℹ️  Please ensure you are logged into Docker Hub: 'docker login'"
}

# Determine build platform (QNAP NAS is usually linux/amd64 or linux/arm64)
# If buildx is available, build multi-arch or target arch:
PLATFORM="${BUILD_PLATFORM:-linux/amd64,linux/arm64}"

build_and_push() {
  local image="$1" context="$2" latest_image="${3:-}"
  local -a tags=(--tag "$image")
  [[ -n "$latest_image" ]] && tags+=(--tag "$latest_image")
  echo "Building multi-architecture image for: $PLATFORM ($image)"
  if docker buildx version &>/dev/null; then
    # Ensure a healthy buildx builder exists, auto-recovering from stale WSL bind mounts
    if docker buildx inspect menu-builder &>/dev/null; then
      if ! docker buildx inspect --bootstrap menu-builder &>/dev/null; then
        echo "⚠️ Detected stale menu-builder container. Recreating builder..."
        docker buildx rm menu-builder 2>/dev/null || true
        docker rm -f buildx_buildkit_menu-builder0 2>/dev/null || true
        docker buildx create --name menu-builder --use
      fi
    else
      docker buildx create --name menu-builder --use
    fi
    docker buildx use menu-builder
    docker buildx build \
      --platform "$PLATFORM" \
      "${tags[@]}" \
      --push \
      "$context"
  else
    echo "⚠️ buildx not found. Falling back to standard docker build..."
    docker build -t "$image" "$context"
    docker push "$image"
    if [[ -n "$latest_image" ]]; then
      docker tag "$image" "$latest_image"
      docker push "$latest_image"
    fi
  fi
}

APP_LATEST=""
UTILITIES_LATEST=""
if [[ "$ALSO_LATEST" -eq 1 ]]; then
  APP_LATEST="$LATEST_IMAGE_NAME"
  UTILITIES_LATEST="$LATEST_UTILITIES_IMAGE_NAME"
fi

build_and_push "$IMAGE_NAME" . "$APP_LATEST"
build_and_push "$UTILITIES_IMAGE_NAME" ./db-utilities "$UTILITIES_LATEST"

echo "=========================================================="
echo "✅ Successfully built and pushed:"
echo "   $IMAGE_NAME"
echo "   $UTILITIES_IMAGE_NAME"
if [[ "$ALSO_LATEST" -eq 1 ]]; then
  echo "   $LATEST_IMAGE_NAME"
  echo "   $LATEST_UTILITIES_IMAGE_NAME"
fi
echo "=========================================================="
echo "On your QNAP, set in .env.production:"
echo "APP_IMAGE=$IMAGE_NAME"
echo "DB_UTILITIES_IMAGE=$UTILITIES_IMAGE_NAME"
