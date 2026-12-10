"""Detect backward-incompatible changes between two OpenAPI 3.x documents.

Usage:
    python -m scripts.check_openapi_breaking --base base.json --head ../web/openapi.json
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any

HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def _resolve_schema(
    schema: dict[str, Any] | None,
    schemas: dict[str, Any],
    seen: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    if not isinstance(schema, dict):
        return {}
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
        name = ref.rsplit("/", 1)[-1]
        if name in seen:
            return {}
        target = schemas.get(name, {})
        return _resolve_schema(target, schemas, seen | {name})
    if "allOf" in schema and isinstance(schema["allOf"], list):
        merged: dict[str, Any] = {"properties": {}, "required": []}
        for sub in schema["allOf"]:
            resolved = _resolve_schema(sub, schemas, seen)
            merged["properties"].update(resolved.get("properties", {}))
            for req in resolved.get("required", []):
                if req not in merged["required"]:
                    merged["required"].append(req)
            if "type" in resolved:
                merged["type"] = resolved["type"]
        return merged
    return schema


def _schema_types(schema: dict[str, Any], schemas: dict[str, Any]) -> tuple[set[str], bool]:
    resolved = _resolve_schema(schema, schemas)
    types: set[str] = set()
    nullable = False

    raw_type = resolved.get("type")
    if isinstance(raw_type, str):
        if raw_type == "null":
            nullable = True
        else:
            types.add(raw_type)
    elif isinstance(raw_type, list):
        for t in raw_type:
            if t == "null":
                nullable = True
            elif isinstance(t, str):
                types.add(t)

    for key in ("anyOf", "oneOf"):
        variants = resolved.get(key)
        if isinstance(variants, list):
            for variant in variants:
                v_types, v_nullable = _schema_types(variant, schemas)
                types |= v_types
                nullable = nullable or v_nullable

    return types, nullable


def _compare_schemas(
    base_schema: dict[str, Any],
    head_schema: dict[str, Any],
    base_defs: dict[str, Any],
    head_defs: dict[str, Any],
    *,
    location: str,
    direction: str,
    seen_pairs: frozenset[tuple[str, str]] = frozenset(),
) -> list[str]:
    issues: list[str] = []
    b_ref = base_schema.get("$ref") if isinstance(base_schema, dict) else None
    h_ref = head_schema.get("$ref") if isinstance(head_schema, dict) else None
    if isinstance(b_ref, str) and isinstance(h_ref, str):
        pair = (b_ref, h_ref)
        if pair in seen_pairs:
            return issues
        seen_pairs = seen_pairs | {pair}

    b_res = _resolve_schema(base_schema, base_defs)
    h_res = _resolve_schema(head_schema, head_defs)

    b_types, b_null = _schema_types(b_res, base_defs)
    h_types, h_null = _schema_types(h_res, head_defs)

    if b_types and h_types and not (b_types <= h_types):
        issues.append(
            f"{location}: incompatible type change ({sorted(b_types)} -> {sorted(h_types)})"
        )
    if direction == "request" and b_null and not h_null:
        issues.append(f"{location}: request value no longer accepts null")
    if direction == "response" and not b_null and h_null:
        issues.append(f"{location}: response value became nullable")

    b_enum = b_res.get("enum")
    h_enum = h_res.get("enum")
    if isinstance(b_enum, list) and isinstance(h_enum, list):
        removed_values = [v for v in b_enum if v not in h_enum]
        if removed_values:
            issues.append(f"{location}: removed enum values {removed_values}")

    # Array items
    if "array" in b_types and "array" in h_types:
        b_items = b_res.get("items")
        h_items = h_res.get("items")
        if isinstance(b_items, dict) and isinstance(h_items, dict):
            issues.extend(
                _compare_schemas(
                    b_items,
                    h_items,
                    base_defs,
                    head_defs,
                    location=f"{location}[]",
                    direction=direction,
                    seen_pairs=seen_pairs,
                )
            )

    # Object properties
    b_props = b_res.get("properties") if isinstance(b_res.get("properties"), dict) else {}
    h_props = h_res.get("properties") if isinstance(h_res.get("properties"), dict) else {}
    b_req = set(b_res.get("required") or [])
    h_req = set(h_res.get("required") or [])

    if direction == "request":
        for prop in sorted(h_req - b_req):
            issues.append(f"{location}.{prop}: added required request property")
        for prop, prop_schema in b_props.items():
            if prop not in h_props:
                issues.append(f"{location}.{prop}: removed request property")
            else:
                issues.extend(
                    _compare_schemas(
                        prop_schema,
                        h_props[prop],
                        base_defs,
                        head_defs,
                        location=f"{location}.{prop}",
                        direction=direction,
                        seen_pairs=seen_pairs,
                    )
                )
    else:
        for prop, prop_schema in b_props.items():
            if prop not in h_props:
                issues.append(f"{location}.{prop}: removed response property")
            else:
                issues.extend(
                    _compare_schemas(
                        prop_schema,
                        h_props[prop],
                        base_defs,
                        head_defs,
                        location=f"{location}.{prop}",
                        direction=direction,
                        seen_pairs=seen_pairs,
                    )
                )

    return issues


def find_breaking_changes(base: dict[str, Any], head: dict[str, Any]) -> list[str]:
    """Return a list of human-readable breaking API changes from base -> head."""
    issues: list[str] = []
    base_paths = base.get("paths") or {}
    head_paths = head.get("paths") or {}
    base_defs = (base.get("components") or {}).get("schemas") or {}
    head_defs = (head.get("components") or {}).get("schemas") or {}

    for path, base_item in base_paths.items():
        if path not in head_paths:
            issues.append(f"Removed path: {path}")
            continue
        head_item = head_paths[path]
        for method, base_op in base_item.items():
            if method.lower() not in HTTP_METHODS:
                continue
            if method not in head_item:
                issues.append(f"Removed operation: {method.upper()} {path}")
                continue
            head_op = head_item[method]
            op_label = f"{method.upper()} {path}"

            # Parameters
            b_params = {
                (p.get("name"), p.get("in")): p for p in (base_op.get("parameters") or [])
            }
            h_params = {
                (p.get("name"), p.get("in")): p for p in (head_op.get("parameters") or [])
            }
            for key, b_p in b_params.items():
                if key not in h_params:
                    issues.append(f"{op_label} param {key[0]} ({key[1]}): removed parameter")
                    continue
                h_p = h_params[key]
                if not b_p.get("required", False) and h_p.get("required", False):
                    issues.append(f"{op_label} param {key[0]}: changed to required")
                if isinstance(b_p.get("schema"), dict) and isinstance(h_p.get("schema"), dict):
                    issues.extend(
                        _compare_schemas(
                            b_p["schema"],
                            h_p["schema"],
                            base_defs,
                            head_defs,
                            location=f"{op_label} param {key[0]}",
                            direction="request",
                        )
                    )
            for key, h_p in h_params.items():
                if key not in b_params and h_p.get("required", False):
                    issues.append(
                        f"{op_label} param {key[0]} ({key[1]}): added required parameter"
                    )

            # Request body
            b_rb = base_op.get("requestBody")
            h_rb = head_op.get("requestBody")
            if isinstance(b_rb, dict) and isinstance(h_rb, dict):
                if not b_rb.get("required", False) and h_rb.get("required", False):
                    issues.append(f"{op_label} requestBody: changed to required")
                b_content = b_rb.get("content") or {}
                h_content = h_rb.get("content") or {}
                for media, b_media in b_content.items():
                    if media not in h_content:
                        issues.append(f"{op_label} requestBody {media}: removed media type")
                        continue
                    if isinstance(b_media.get("schema"), dict) and isinstance(
                        h_content[media].get("schema"), dict
                    ):
                        issues.extend(
                            _compare_schemas(
                                b_media["schema"],
                                h_content[media]["schema"],
                                base_defs,
                                head_defs,
                                location=f"{op_label} requestBody",
                                direction="request",
                            )
                        )
            elif b_rb is None and isinstance(h_rb, dict) and h_rb.get("required", False):
                issues.append(f"{op_label} requestBody: added required request body")

            # Success (2xx) responses
            b_resps = base_op.get("responses") or {}
            h_resps = head_op.get("responses") or {}
            for code, b_resp in b_resps.items():
                if not str(code).startswith("2"):
                    continue
                if code not in h_resps:
                    issues.append(f"{op_label} response {code}: removed success response")
                    continue
                b_content = b_resp.get("content") or {}
                h_content = h_resps[code].get("content") or {}
                for media, b_media in b_content.items():
                    if media not in h_content:
                        issues.append(f"{op_label} response {code} {media}: removed media type")
                        continue
                    if isinstance(b_media.get("schema"), dict) and isinstance(
                        h_content[media].get("schema"), dict
                    ):
                        issues.extend(
                            _compare_schemas(
                                b_media["schema"],
                                h_content[media]["schema"],
                                base_defs,
                                head_defs,
                                location=f"{op_label} response {code}",
                                direction="response",
                            )
                        )

    # Also check ErrorCode enum stability if present in both schemas
    if "ErrorCode" in base_defs and "ErrorCode" in head_defs:
        issues.extend(
            _compare_schemas(
                base_defs["ErrorCode"],
                head_defs["ErrorCode"],
                base_defs,
                head_defs,
                location="components.schemas.ErrorCode",
                direction="response",
            )
        )

    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check OpenAPI specs for breaking changes.")
    parser.add_argument("--base", type=Path, required=True, help="Baseline OpenAPI JSON file.")
    parser.add_argument("--head", type=Path, required=True, help="New OpenAPI JSON file.")
    args = parser.parse_args(argv)

    base_doc = json.loads(args.base.read_text(encoding="utf-8-sig"))
    head_doc = json.loads(args.head.read_text(encoding="utf-8-sig"))
    issues = find_breaking_changes(base_doc, head_doc)
    if issues:
        print("Breaking OpenAPI changes detected:", file=sys.stderr)
        for item in issues:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("No breaking OpenAPI changes detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
