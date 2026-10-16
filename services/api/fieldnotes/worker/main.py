"""Shared durable worker: note cleanup, source jobs, and private orphan sweeping."""

import argparse
import time

from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError

from fieldnotes.config import Settings
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.ingestion.jobs import process_one, sweep_orphans
from fieldnotes.providers.blobs import LocalBlobStore


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--once", action="store_true", help="Attempt one note cleanup and one source job, then exit"
    )
    mode.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    store = LocalBlobStore(settings.blob_root)
    last_sweep = time.monotonic()
    engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)
    try:
        if args.check:
            with engine.connect() as conn:
                conn.execute(select(1))
            print("Worker database ready. Note cleanup and leased UTF-8 source processing enabled.")
            return
        if args.sweep:
            print(f"Unattached source originals removed: {sweep_orphans(engine, store)}")
            return
        while True:
            try:
                note_work = cleanup_one(engine)
                source_work = process_one(engine, store, settings)
                worked = note_work or source_work
                if not args.once and time.monotonic() - last_sweep >= 300:
                    sweep_orphans(engine, store)
                    last_sweep = time.monotonic()
            except (SQLAlchemyError, OSError):
                # Avoid SQL parameters, source text, or credentials in error logs.
                print(
                    "Worker operation failed; unfinished work remains pending for retry.",
                    flush=True,
                )
                if args.once:
                    raise SystemExit(1) from None
                worked = False
            if args.once:
                return
            if not worked:
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
