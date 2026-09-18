"""Print SQLite schema and matching rows using an immutable read-only connection."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("terms", nargs="*")
    args = parser.parse_args()
    uri = args.database.resolve().as_uri() + "?mode=ro&immutable=1"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    print("TABLES", tables)
    for table in tables:
        columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
        print("SCHEMA", table, columns)
        if not args.terms:
            continue
        for row in connection.execute(f'SELECT * FROM "{table}"'):
            rendered = " | ".join("" if value is None else str(value) for value in row)
            if any(term.casefold() in rendered.casefold() for term in args.terms):
                print("MATCH", table, dict(row))


if __name__ == "__main__":
    main()
