#!/usr/bin/env python3
"""Validate fashion_taxonomy.json using the authoritative taxonomy loader.

Exit 0 on success, non-zero on any violation.
"""

import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER_DIR))

from app.taxonomy.loader import load_taxonomy  # noqa: E402

TAXONOMY_PATH = Path(__file__).resolve().parent.parent / "data" / "taxonomy" / "fashion_taxonomy.json"


def main() -> int:
    try:
        load_taxonomy(TAXONOMY_PATH)
    except Exception as exc:
        print(f"FAIL — {exc}", file=sys.stderr)
        return 1
    print(f"OK — {TAXONOMY_PATH.name} is valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
