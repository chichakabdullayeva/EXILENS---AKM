"""Restore an EXILENS backup into an empty database.

Usage (from product/backend, with the same EXILENS_BACKUP_KEY or platform encryption key as when it was made):

    .venv\\Scripts\\python.exe tools\\restore_backup.py exilens-backup-20261201-0600.json.gz.enc postgresql+psycopg://...

The target database must be empty; tables are created first. Nothing is overwritten.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    from sqlalchemy import create_engine

    from app.backup import restore
    counts = restore(Path(argv[1]).read_bytes(), create_engine(argv[2]))
    print(f"Restored {sum(counts.values())} rows in {len(counts)} tables.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
