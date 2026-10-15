"""Durable database-only note cleanup; ingestion handlers remain pending M2."""

import argparse
import time

from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError

from fieldnotes.config import Settings
from fieldnotes.domain.deletions import cleanup_one


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--once", action="store_true", help="Attempt one pending cleanup and exit")
    args = parser.parse_args()
    engine = create_engine(Settings().database_url, hide_parameters=True, pool_pre_ping=True)
    try:
        if args.check:
            with engine.connect() as conn:
                conn.execute(select(1))
            print("Worker database ready. Note cleanup enabled; ingestion handlers pending M2.")
            return
        while True:
            try:
                worked = cleanup_one(engine)
            except SQLAlchemyError:
                # Avoid SQL parameters, source text, or credentials in error logs.
                print("Note cleanup failed; transaction rolled back and will retry.", flush=True)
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
