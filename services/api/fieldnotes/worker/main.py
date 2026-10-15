"""Shared-project worker entry point. No durable job types are implemented before M2."""

import argparse

from sqlalchemy import create_engine, select

from fieldnotes.config import Settings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    engine = create_engine(Settings().database_url, hide_parameters=True)
    with engine.connect() as conn:
        conn.execute(select(1))
    print("Worker database ready. Ingestion job handlers are pending M2.")


if __name__ == "__main__":
    main()
