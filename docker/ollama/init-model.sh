#!/bin/sh
# Download OLLAMA_MODEL into the Ollama server's volume only if it is not already there.
# Runs as the one-shot `ollama-init` service (USE_DOCKER_OLLAMA=y), or by hand:
#   docker compose run --rm ollama-init
set -eu
: "${OLLAMA_MODEL:?OLLAMA_MODEL is not set}"

if ollama show "$OLLAMA_MODEL" >/dev/null 2>&1; then
  echo "Model $OLLAMA_MODEL is already present; nothing to download."
else
  echo "Model $OLLAMA_MODEL not found; downloading (one time)..."
  ollama pull "$OLLAMA_MODEL"
  echo "Model $OLLAMA_MODEL is ready."
fi
