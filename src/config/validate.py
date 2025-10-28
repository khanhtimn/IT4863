#!/usr/bin/env python3
"""Validate configuration (config.json + .env).

Place this under `src/config` so it can be run directly from the repository root:

    python src/config/validate.py

Checks performed:
- config expansion
- Elasticsearch ping
- Tesseract binary
- pdftoppm availability
"""
import sys
from pathlib import Path

from src.config.loader import get_config


def main() -> int:
    cfg = get_config()
    print("Loaded config (after expanding .env):\n")

    es_url = cfg.get('elasticsearch', 'url')
    print(f"Elasticsearch URL: {es_url}")
    index_name = cfg.get('elasticsearch', 'index_name')
    print(f"Index name: {index_name}\n")

    # Run validate
    res = cfg.validate()

    if res.get('ok'):
        print("Validation OK — all checks passed.")
        return 0

    print("Validation failed:\n")
    for err in res.get('errors', []):
        print(f"ERROR: {err}")
    for warn in res.get('warnings', []):
        print(f"WARNING: {warn}")

    return 2


if __name__ == '__main__':
    raise SystemExit(main())
