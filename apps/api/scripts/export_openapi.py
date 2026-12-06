"""Export or verify the FastAPI OpenAPI schema against packages/api-client/openapi.json."""

import argparse
import json
import sys
from pathlib import Path

from hookpilot.main import create_app


def get_output_path() -> Path:
    """Resolve <repo_root>/packages/api-client/openapi.json."""
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "packages" / "api-client" / "openapi.json"


def render_openapi_json() -> str:
    """Serialize the FastAPI OpenAPI specification deterministically."""
    app = create_app()
    schema = app.openapi()
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main() -> int:
    """CLI entrypoint for exporting or checking the OpenAPI specification."""
    parser = argparse.ArgumentParser(description="Export or check HookPilot OpenAPI schema.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that packages/api-client/openapi.json matches the current FastAPI app.",
    )
    args = parser.parse_args()

    output_path = get_output_path()
    rendered = render_openapi_json()

    if args.check:
        if not output_path.exists():
            print(
                f"OpenAPI schema file missing: {output_path}. Run 'npm run contract:sync'.",
                file=sys.stderr,
            )
            return 1

        existing = output_path.read_text(encoding="utf-8")
        if existing != rendered:
            print(
                f"OpenAPI contract drift detected in {output_path}. Run 'npm run contract:sync'.",
                file=sys.stderr,
            )
            return 1

        print(f"OpenAPI schema is up to date ({output_path}).")
        return 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered, encoding="utf-8")
    print(f"Exported OpenAPI schema to {output_path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
