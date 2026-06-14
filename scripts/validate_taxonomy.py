#!/usr/bin/env python3
"""Validate fashion_taxonomy.json against the spec rules.

Exit 0 on success, non-zero on any violation.
"""

import json
import sys
from pathlib import Path

TAXONOMY_PATH = Path(__file__).resolve().parent.parent / "data" / "taxonomy" / "fashion_taxonomy.json"
REQUIRED_AXES = {"category", "pattern", "fabric", "color", "style"}
MIN_ENTRIES_PER_AXIS = 5


def validate(path: Path) -> list[str]:
    errors: list[str] = []

    if not path.exists():
        return [f"File not found: {path}"]

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON: {exc}"]

    if not isinstance(data, dict):
        return ["Root must be a JSON object"]

    keys = set(data.keys())
    if keys != REQUIRED_AXES:
        missing = REQUIRED_AXES - keys
        extra = keys - REQUIRED_AXES
        if missing:
            errors.append(f"Missing axes: {missing}")
        if extra:
            errors.append(f"Unknown axes: {extra}")
        return errors

    for axis_name in sorted(REQUIRED_AXES):
        values = data[axis_name]
        if not isinstance(values, list):
            errors.append(f"{axis_name}: must be an array")
            continue

        if len(values) < MIN_ENTRIES_PER_AXIS:
            errors.append(f"{axis_name}: has {len(values)} entries, need >= {MIN_ENTRIES_PER_AXIS}")

        if len(set(values)) != len(values):
            seen: set[str] = set()
            for v in values:
                if v in seen:
                    errors.append(f"{axis_name}: duplicate value {v!r}")
                seen.add(v)

        for v in values:
            if not isinstance(v, str) or not v:
                errors.append(f"{axis_name}: non-string or empty value: {v!r}")
                continue
            if v != v.lower():
                errors.append(f"{axis_name}: not lowercase: {v!r}")
            if v.strip() != v:
                errors.append(f"{axis_name}: leading/trailing whitespace: {v!r}")

        if values != sorted(values):
            errors.append(f"{axis_name}: not sorted alphabetically")

    return errors


def main() -> int:
    errors = validate(TAXONOMY_PATH)
    if errors:
        print(f"FAIL — {len(errors)} violation(s):", file=sys.stderr)
        for e in errors:
            print(f"  • {e}", file=sys.stderr)
        return 1
    print(f"OK — {TAXONOMY_PATH.name} is valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
