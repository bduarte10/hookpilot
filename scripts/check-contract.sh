#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OPENAPI_JSON="${ROOT_DIR}/packages/api-client/openapi.json"
SCHEMA_DTS="${ROOT_DIR}/packages/api-client/src/schema.d.ts"
# Guard: BSD mktemp (macOS) only randomizes trailing X's. A template with characters
# after its X's creates a fixed path, so concurrent verify.sh runs collide.
if grep -nE 'mktemp[^)]*X+[^X")'"'"' ]' "${ROOT_DIR}"/scripts/*.sh; then
  echo "mktemp templates in scripts/ must end in X's (BSD mktemp); see lines above." >&2
  exit 1
fi

TMP_SCHEMA="$(mktemp /tmp/hookpilot-schema.XXXXXX)"

cleanup() {
  rm -f "${TMP_SCHEMA}"
}
trap cleanup EXIT

echo "[1/2] Checking FastAPI OpenAPI JSON against packages/api-client/openapi.json..."
(
  cd "${ROOT_DIR}/apps/api"
  uv run python scripts/export_openapi.py --check
)

if [[ ! -f "${SCHEMA_DTS}" ]]; then
  echo "Generated TypeScript schema missing: ${SCHEMA_DTS}. Run 'npm run contract:sync'." >&2
  exit 1
fi

echo "[2/2] Checking generated TypeScript definitions for drift..."
"${ROOT_DIR}/node_modules/.bin/openapi-typescript" "${OPENAPI_JSON}" -o "${TMP_SCHEMA}" >/dev/null
diff -u "${SCHEMA_DTS}" "${TMP_SCHEMA}"
echo "OpenAPI and TypeScript client contract verified with zero drift."
