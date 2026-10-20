"""Shared durable worker: answers, cleanup, source jobs, indexing and private orphan sweeping."""

import argparse
import time

from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError

from fieldnotes.config import Settings
from fieldnotes.domain.accounts import expire_guest
from fieldnotes.domain.answers import process_one as answer_one
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.domain.lifecycle import erasure_one, export_one
from fieldnotes.ingestion.jobs import process_one, reap_parsers, sweep_orphans
from fieldnotes.ingestion.pdf import check_runtime
from fieldnotes.ingestion.pdf_contract import ParserFailure
from fieldnotes.providers.blobs import LocalBlobStore
from fieldnotes.providers.embeddings import EmbeddingUnavailable, get_embedder
from fieldnotes.retrieval.indexing import expire_snapshots, index_one
from fieldnotes.retrieval.semantic import embed_one


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--once",
        action="store_true",
        help="Attempt one answer run, cleanup, source job and indexing pass, then exit",
    )
    mode.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    store = LocalBlobStore(settings.blob_root)
    last_sweep = time.monotonic()
    last_reap = 0.0
    last_search_sweep = 0.0
    engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)
    try:
        if args.check:
            with engine.connect() as conn:
                conn.execute(select(1))
            try:
                check_runtime()
            except ParserFailure:
                print("Restricted PDF runtime unavailable. Check Docker and run make parser-build.")
                raise SystemExit(1) from None
            print("Worker database and restricted PDF runtime ready. Source processing enabled.")
            return
        if args.sweep:
            print(f"Unattached source originals removed: {sweep_orphans(engine, store)}")
            return
        while True:
            try:
                if time.monotonic() - last_search_sweep >= 300:
                    expire_snapshots(engine)
                    last_search_sweep = time.monotonic()
                if time.monotonic() - last_reap >= 10:
                    reap_parsers(engine)
                    last_reap = time.monotonic()
                guest_work = expire_guest(engine)
                export_work = export_one(engine, settings)
                erasure_work = erasure_one(engine, settings)
                answer_work = answer_one(engine, settings)
                note_work = cleanup_one(engine)
                source_work = process_one(engine, store, settings)
                source_index = index_one(engine, "source")
                note_index = index_one(engine, "note")
                semantic_work = False
                try:
                    embedder = get_embedder(settings)
                    if embedder is not None:
                        semantic_work = embed_one(engine, embedder, "source")
                        semantic_work = embed_one(engine, embedder, "note") or semantic_work
                except EmbeddingUnavailable:
                    pass  # Missing model assets never block capture, saves or lexical indexing.
                worked = (
                    guest_work
                    or export_work
                    or erasure_work
                    or answer_work
                    or note_work
                    or source_work
                    or source_index
                    or note_index
                    or semantic_work
                )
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
