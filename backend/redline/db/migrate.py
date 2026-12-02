"""Apply numbered SQL migrations in order (CLAUDE.md: plain SQL, no Alembic).

    python -m redline.db.migrate

Files: redline/db/migrations/NNNN_name.sql, applied in filename order. Each file runs in
its own transaction together with the row that records it in schema_migrations, so a
failing migration leaves nothing half-applied and is retried next time. Running it again
is a no-op.
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

from redline.db.connection import connect

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

BOOKKEEPING = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     text PRIMARY KEY,
    applied_at  timestamptz NOT NULL DEFAULT now()
)
"""


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    files = sorted(directory.glob("[0-9][0-9][0-9][0-9]_*.sql"))
    versions = [f.name[:4] for f in files]
    if len(versions) != len(set(versions)):
        raise RuntimeError(f"duplicate migration numbers in {directory}: {versions}")
    return files


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations. Returns the file names applied (empty if up to date)."""
    with conn.transaction():
        conn.execute(BOOKKEEPING)
    applied = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
    done: list[str] = []
    for path in migration_files(directory):
        version = path.name[:4]
        if version in applied:
            continue
        with conn.transaction():
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
        done.append(path.name)
    return done


def main() -> int:
    with connect() as conn:
        done = migrate(conn)
    if done:
        for name in done:
            print(f"applied {name}")
    else:
        print("database is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
