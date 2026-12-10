"""Export or verify the FastAPI OpenAPI contract (web/openapi.json).

Usage:
    python -m scripts.export_openapi
    python -m scripts.export_openapi --check
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.main import create_app

DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "web" / "openapi.json"


def build_openapi_dict() -> dict[str, Any]:
    app = create_app()
    return app.openapi()


def serialize_openapi(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def check_openapi_file(path: Path = DEFAULT_OUTPUT) -> bool:
    if not path.exists():
        return False
    expected = serialize_openapi(build_openapi_dict())
    actual = path.read_text(encoding="utf-8")
    return actual == expected


def write_openapi_file(path: Path = DEFAULT_OUTPUT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = serialize_openapi(build_openapi_dict())
    path.write_text(content, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export or verify web/openapi.json.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Path to the OpenAPI JSON file (default: ../web/openapi.json).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the committed OpenAPI file differs from the live app schema.",
    )
    args = parser.parse_args(argv)

    if args.check:
        if check_openapi_file(args.output):
            print(f"OpenAPI contract is up to date: {args.output}")
            return 0
        print(
            f"OpenAPI contract drift detected in {args.output}. "
            "Run `python -m scripts.export_openapi` and `npm run gen:api`.",
            file=sys.stderr,
        )
        return 1

    write_openapi_file(args.output)
    print(f"Wrote OpenAPI contract to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
