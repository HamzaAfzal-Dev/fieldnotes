"""Built-app loopback deployment on the user's machine; separate persistent local data."""

import argparse
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import create_engine, text

from fieldnotes.config import Settings
from fieldnotes.providers import answer_models
from fieldnotes.providers import ollama_answers as generation
from fieldnotes.providers.embeddings import get_embedder

ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = ROOT / ".data" / "local-deployment"
ORIGIN = "http://localhost:5183"
APP_URL = "postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_local"
ADMIN_URL = "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_local"


def settings() -> Settings:
    path = DIRECTORY / "credentials.json"
    if not path.exists():
        raise ValueError("Run make local-deploy-setup first")
    credentials = json.loads(path.read_text())
    # Explicit values for every field prevent a development .env or inherited
    # hosted configuration from changing this narrowly scoped deployment.
    values = {name: field.default for name, field in Settings.model_fields.items()}
    values.update(
        environment="local",
        password_auth_enabled=True,
        contact_email="hamzaafzal.dev@gmail.com",
        database_url=APP_URL,
        origin=ORIGIN,
        session_secret=credentials["session_secret"],
        blob_root=DIRECTORY / "source-blobs",
        embedding_backend="off",
        answer_backend="fake",
    )
    requested = os.environ.get("FIELDNOTES_LOCAL_ANSWER_BACKEND", "groq")
    if requested not in {"local", "groq"}:
        raise ValueError("Unknown built deployment answer backend")
    if requested == "local":
        values["embedding_backend"] = "local"
        model_profile = generation.MODEL_ROOT / "profile.json"
        if model_profile.exists():
            installed = json.loads(model_profile.read_text())
            if installed != {
                "model": generation.MODEL,
                "digest": generation.MODEL_DIGEST,
                "protocol": generation.VERSION,
            }:
                raise ValueError(
                    "Installed generation profile differs from the pinned configuration"
                )
            values["answer_backend"] = "ollama"
        if answer_models.descriptor().exists():
            installed = json.loads(answer_models.descriptor().read_text())
            if installed != {
                "version": answer_models.VERSION,
                "models": answer_models.MODELS,
                "qwen35_tag_manifest": answer_models.TAG_MANIFEST,
            }:
                raise ValueError("Installed model selection descriptor differs from pinned catalog")
            values.update(
                answer_backend="ollama",
                answer_model="qwen3.5:4b",
                answer_models=",".join(answer_models.MODELS),
                answer_timeout_seconds=3600,
            )
    if requested == "groq":
        values.update(
            answer_backend="groq",
            answer_models="",
            answer_model="qwen3:1.7b",
            answer_timeout_seconds=60,
        )
    values["_env_file"] = None
    return Settings(**values)


def backend_environment(config: Settings) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("FIELDNOTES_")}
    for name, value in config.model_dump(mode="json").items():
        env["FIELDNOTES_" + name.upper()] = "" if value is None else str(value)
    return env


def prepare() -> None:
    DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = DIRECTORY / "credentials.json"
    if not path.exists():
        with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            json.dump({"session_secret": secrets.token_urlsafe(48)}, stream)
    config = settings()
    controller = create_engine(
        ADMIN_URL.rsplit("/", 1)[0] + "/postgres",
        isolation_level="AUTOCOMMIT",
        hide_parameters=True,
    )
    try:
        with controller.connect() as conn:
            if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname='fieldnotes_local'")):
                conn.execute(text("CREATE DATABASE fieldnotes_local"))
    finally:
        controller.dispose()
    admin = create_engine(ADMIN_URL, hide_parameters=True)
    try:
        with admin.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    finally:
        admin.dispose()
    env = backend_environment(config) | {"FIELDNOTES_MIGRATION_URL": ADMIN_URL}
    for command, directory in [
        ([sys.executable, "-m", "alembic", "upgrade", "head"], ROOT / "services/api"),
        ([sys.executable, "-m", "fieldnotes.seed"], ROOT),
    ]:
        result = subprocess.run(command, cwd=directory, env=env, capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError("Local deployment migration/seed failed; existing data was preserved")
    print("Separate fieldnotes_local database migrated; synthetic seed accepted.")


def build_fingerprint(directory: Path) -> str:
    checksum = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        checksum.update(str(path.relative_to(directory)).encode())
        checksum.update(hashlib.sha256(path.read_bytes()).digest())
    return checksum.hexdigest()


def available_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def built_gateway(api_origin: str, origin: str) -> Iterator[str]:
    """Exercise the built Node/Caddy boundary against a disposable API/database."""
    address, api = urlsplit(origin), urlsplit(api_origin)
    if (
        address.scheme != "http"
        or address.hostname != "localhost"
        or not address.port
        or api.scheme != "http"
        or api.hostname != "127.0.0.1"
        or not api.port
        or address.path
        or address.query
        or address.fragment
        or address.username is not None
        or api.path
        or api.query
        or api.fragment
        or api.username is not None
    ):
        raise ValueError("Deployment probes require explicit HTTP loopback origins")
    env = {key: value for key, value in os.environ.items() if not key.startswith("FIELDNOTES_")}
    env.update(
        {
            "HOST": "127.0.0.1",
            "PORT": str(available_port()),
            "ORIGIN": origin,
            "NODE_ENV": "production",
            "FIELDNOTES_LOCAL_GATEWAY_PORT": str(address.port),
            "FIELDNOTES_LOCAL_API_TARGET": api.netloc,
        }
    )
    env["FIELDNOTES_LOCAL_WEB_PORT"] = env["PORT"]
    children = []
    try:
        for command in [
            ["node", str(ROOT / "apps/web/build/index.js")],
            ["caddy", "run", "--config", str(ROOT / "infra/local.Caddyfile")],
        ]:
            children.append(
                subprocess.Popen(
                    command,
                    cwd=ROOT,
                    env=env,
                    start_new_session=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
        deadline = time.monotonic() + 20
        with httpx.Client(timeout=2, trust_env=False) as client:
            while True:
                if any(child.poll() is not None for child in children):
                    raise ValueError("Compiled deployment probe process exited")
                try:
                    html = client.get(origin + "/library")
                    if (
                        html.status_code == 200
                        and client.get(origin + "/api/health").status_code == 200
                    ):
                        if "@vite/client" in html.text:
                            raise ValueError("Deployment probe served a development frontend")
                        break
                except httpx.HTTPError:
                    pass
                if time.monotonic() > deadline:
                    raise ValueError("Compiled deployment probe timed out")
                time.sleep(0.05)
        yield origin
    finally:
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for child in children:
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=5)


def run() -> None:
    config = settings()
    if not shutil.which("caddy") or not shutil.which("node"):
        raise ValueError("Install Caddy and Node before starting the local deployment")
    build = ROOT / "apps/web/build/index.js"
    if not build.is_file():
        raise ValueError("Run make local-deploy-setup to build the frontend")
    from fieldnotes.account_bootstrap import prepare_owner

    if prepare_owner(config, DIRECTORY):
        print(
            "Set your owner password using .data/local-deployment/owner-setup-link.txt", flush=True
        )
    provider = get_embedder(config)
    for port in [4183, 5183, 8003]:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                raise ValueError("A local deployment port is already in use") from None
    with (DIRECTORY / "run.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("The local deployment is already running") from None
        env = backend_environment(config)
        frontend_env = {
            key: value for key, value in os.environ.items() if not key.startswith("FIELDNOTES_")
        } | {"NODE_ENV": "production", "ORIGIN": ORIGIN, "HOST": "127.0.0.1", "PORT": "4183"}
        caddy = ["caddy", "run", "--config", str(ROOT / "infra/local.Caddyfile")]
        children: dict[str, subprocess.Popen[bytes]] = {}
        stop = Event()

        def signal_stop(signum: int, frame: Any) -> None:
            stop.set()

        previous = {sig: signal.signal(sig, signal_stop) for sig in [signal.SIGINT, signal.SIGTERM]}
        try:
            for name, command, child_env in [
                (
                    "api",
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "fieldnotes.api.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "8003",
                        "--no-access-log",
                        "--no-proxy-headers",
                    ],
                    env,
                ),
                ("worker", [sys.executable, "-m", "fieldnotes.worker.main"], env),
                ("web", ["node", str(build)], frontend_env),
                ("proxy", caddy, frontend_env),
            ]:
                children[name] = subprocess.Popen(
                    command,
                    cwd=ROOT,
                    env=child_env,
                    start_new_session=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            deadline = time.monotonic() + 30
            with httpx.Client(timeout=2, trust_env=False) as client:
                while not stop.is_set():
                    if any(child.poll() is not None for child in children.values()):
                        raise ValueError("A local deployment process exited during startup")
                    try:
                        ready = client.get(ORIGIN + "/api/health").status_code == 200
                        ready = ready and client.get(ORIGIN + "/library").status_code == 200
                        if ready:
                            break
                    except httpx.HTTPError:
                        pass
                    if time.monotonic() > deadline:
                        raise ValueError("Local deployment readiness timed out")
                    stop.wait(0.1)
            revision = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5
            ).stdout.strip()
            record = {
                "origin": ORIGIN,
                "answer_backend": config.answer_backend,
                "answer_model_digest": generation.MODEL_DIGEST
                if config.answer_backend == "ollama"
                else None,
                "git_revision": revision,
                "profile_id": provider.profile_id if provider else None,
                "frontend_sha256": build_fingerprint(build.parent),
                "processes": {name: child.pid for name, child in children.items()},
                "mode": "built frontend, local identity, loopback only; no hosted production claim",
            }
            (DIRECTORY / "running.json").write_text(json.dumps(record, indent=2) + "\n")
            print("Local deployment ready: " + ORIGIN + "/library", flush=True)
            print(
                "Ctrl+C stops its processes; its separate database and originals persist.",
                flush=True,
            )
            while not stop.wait(0.5):
                if any(child.poll() is not None for child in children.values()):
                    raise ValueError("A local deployment process exited; stopping its peers")
        finally:
            for child in children.values():
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            deadline = time.monotonic() + 30
            for child in children.values():
                try:
                    child.wait(timeout=max(0.1, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=5)
            (DIRECTORY / "running.json").unlink(missing_ok=True)
            for sig, handler in previous.items():
                signal.signal(sig, handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "run"])
    args = parser.parse_args()
    try:
        prepare() if args.command == "setup" else run()
    except Exception:
        raise SystemExit(
            "Local deployment failed. Check dependencies, ports and configuration."
        ) from None


if __name__ == "__main__":
    main()
