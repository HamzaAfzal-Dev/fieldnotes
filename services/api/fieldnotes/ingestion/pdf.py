"""Host-side Docker boundary. Uploaded bytes never select commands, paths or mounts."""

import hashlib
import json
import subprocess
import threading
import time
from collections.abc import Callable
from uuid import uuid4

from fieldnotes.ingestion.pdf_contract import (
    MAX_OUTPUT,
    PDF_ERRORS,
    PDF_IMAGE,
    Extraction,
    ParserFailure,
    pdf_result,
)


def sandbox_command(name: str) -> list[str]:
    command = [
        "docker",
        "run",
        "--rm",
        "--interactive",
        "--init",
        "--pull=never",
        "--name",
        name,
        "--label",
        "fieldnotes.parser=pdf-v1",
        "--network=none",
        "--read-only",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=384m",
        "--memory-swap=384m",
        "--cpus=1",
        "--pids-limit=32",
        "--ulimit",
        "cpu=15:15",
        "--ulimit",
        "core=0:0",
        "--ulimit",
        "nofile=64:64",
        "--ulimit",
        "fsize=16777216:16777216",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
        PDF_IMAGE,
        "/parser/pdf_child.py",
    ]
    # Docker CLI may inherit configured daemon-client proxy credentials by default.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY", "NO_PROXY"):
        command[2:2] = ["--env", name + "=", "--env", name.lower() + "="]
    return command


def discard_container(name: str) -> None:
    try:
        subprocess.run(
            ["docker", "rm", "--force", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        # The container has an independent 25-second alarm and finite CPU budget.
        return


def check_runtime() -> None:
    try:
        result = subprocess.run(
            ["docker", "info", "--format", "{{json .}}"],
            capture_output=True,
            timeout=5,
            check=True,
        )
        subprocess.run(
            ["docker", "image", "inspect", PDF_IMAGE, "--format", "{{.Id}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=True,
        )
        info = json.loads(result.stdout)
        if (
            info.get("CgroupVersion") != "2"
            or not any("seccomp" in option for option in info.get("SecurityOptions", []))
            or not all(info.get(key) for key in ["MemoryLimit", "CpuCfsQuota", "PidsLimit"])
        ):
            raise ParserFailure("parser_unavailable", True)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ParserFailure("parser_unavailable", True) from None


def database_scope(database_identity: str) -> str:
    return hashlib.sha256(database_identity.encode()).hexdigest()


def extract_pdf(
    data: bytes,
    heartbeat: Callable[[], bool],
    max_chars: int,
    lease_token: str | None = None,
    scope: str = "synthetic-probe",
) -> Extraction:
    check_runtime()
    if not heartbeat():
        raise ParserFailure("cancelled")
    name = "fieldnotes-pdf-" + (lease_token.replace("-", "") if lease_token else uuid4().hex)
    output = bytearray()
    overflow = threading.Event()
    try:
        command = sandbox_command(name)
        command[2:2] = ["--label", "fieldnotes.parser_scope=" + scope]
        # A completed create is required before cancellation can remove the container.
        # Killing `docker run` during its create/start handoff can leave a never-started orphan.
        command[1] = "create"
        subprocess.run(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True
        )
        process = subprocess.Popen(
            ["docker", "start", "--attach", "--interactive", name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        discard_container(name)
        raise ParserFailure("parser_unavailable", True) from None
    assert process.stdin and process.stdout
    stdin, stdout = process.stdin, process.stdout

    def write_input() -> None:
        try:
            stdin.write(data)
            stdin.close()
        except OSError:
            pass  # An early bounded parser failure closes its input normally.

    def read_output() -> None:
        while chunk := stdout.read(65536):
            if len(output) + len(chunk) > MAX_OUTPUT:
                overflow.set()
                return
            output.extend(chunk)

    writer = threading.Thread(target=write_input, daemon=True)
    reader = threading.Thread(target=read_output, daemon=True)
    writer.start()
    reader.start()
    deadline, next_heartbeat = time.monotonic() + 40, time.monotonic()
    try:
        while True:
            if overflow.is_set():
                raise ParserFailure("pdf_resource_limit")
            if time.monotonic() >= deadline:
                raise ParserFailure("extraction_timeout")
            if time.monotonic() >= next_heartbeat:
                if not heartbeat():
                    raise ParserFailure("cancelled")
                next_heartbeat = time.monotonic() + 2
            try:
                process.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                continue
        reader.join(timeout=2)
        writer.join(timeout=2)
        if overflow.is_set() or reader.is_alive():
            raise ParserFailure("pdf_resource_limit")
        if process.returncode in {125, 126, 127}:
            raise ParserFailure("parser_unavailable", True)
        if process.returncode in {137, 152}:
            raise ParserFailure("pdf_resource_limit")
        if process.returncode == 142:
            raise ParserFailure("extraction_timeout")
        if process.returncode != 0:
            raise ParserFailure("corrupt_pdf")
        try:
            result = json.loads(output)
        except (ValueError, UnicodeError, RecursionError):
            raise ParserFailure("parser_output_invalid") from None
        if not isinstance(result, dict):
            raise ParserFailure("parser_output_invalid")
        if (
            set(result) == {"error"}
            and isinstance(result["error"], str)
            and result["error"] in PDF_ERRORS
        ):
            raise ParserFailure(result["error"], result["error"] == "parser_unavailable")
        if set(result) != {"pages"}:
            raise ParserFailure("parser_output_invalid")
        return pdf_result(result["pages"], max_chars)
    finally:
        # Also runs on cancellation, lost lease, DB failure and ordinary shutdown.
        discard_container(name)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        writer.join(timeout=2)
        reader.join(timeout=2)
        stdin.close()
        stdout.close()
