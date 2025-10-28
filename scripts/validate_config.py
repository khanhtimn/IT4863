#!/usr/bin/env python3
"""Validate configuration (config.json + .env) quickly.

Checks:
- config expansion
- Elasticsearch ping
- Tesseract binary
- pdftoppm availability
"""
import sys
from src.config.loader import get_config


def main():
    cfg = get_config()
    print("Loaded config from config.json (expanded with .env):\n")

    # Print some key values (masked)
    es_url = cfg.get('elasticsearch', 'url')
    print(f"Elasticsearch URL: {es_url}")
    index_name = cfg.get('elasticsearch', 'index_name')
    print(f"Index name: {index_name}")

    # Validate
    res = cfg.validate()

    if res.get('ok'):
        print("\nValidation OK — all checks passed.")
        return 0

    print("\nValidation failed:\n")
    for err in res.get('errors', []):
        print(f"ERROR: {err}")
    for warn in res.get('warnings', []):
        print(f"WARNING: {warn}")

    return 2


if __name__ == '__main__':
    sys.exit(main())
