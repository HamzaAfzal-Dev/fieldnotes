import json
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from fieldnotes.ingestion import pdf
from fieldnotes.ingestion.jobs import process_one
from fieldnotes.ingestion.pdf_contract import PDF_PIPELINE, ParserFailure, pdf_result
from fieldnotes.persistence.schema import source_generations
from tests.pdf_fixtures import research_pdf, unsupported_pdf
from tests.test_sources import base, remove, run


def upload_pdf(tenant: dict[str, Any], data: bytes, key: str = "pdf") -> dict[str, Any]:
    response = tenant["client"].post(
        base(tenant) + "/imports",
        files={"file": ("synthetic.pdf", data, "application/pdf")},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 202
    return dict(response.json())


def test_pdf_admission_real_sandbox_publication_page_ranges_and_erasure(
    tenant: dict[str, Any],
) -> None:
    raw = research_pdf(blank_middle=True)
    source = upload_pdf(tenant, raw)
    assert source["kind"] == "pdf" and source["active_generation_id"] is None
    assert run(tenant)
    client, url = tenant["client"], base(tenant) + "/sources/" + source["id"]
    ready = client.get(url).json()
    assert ready["active_generation_id"] and not ready["lexical_ready"]
    first = client.get(url + "/text").json()
    assert first["page_number"] == 1 and len(first["pages"]) == 3
    assert first["pages"][1]["empty"] and len(first["warnings"]) == 2
    assert "Café" in first["text"] and "ﬁ" in first["text"]
    assert "Left column" in first["text"] and "Right column" in first["text"]
    assert "Table:" in first["text"] and "    return evidence" in first["text"]
    assert "Synthetic footer" in first["text"]
    generation = first["generation_id"]
    empty = client.get(url + "/text", params={"generation_id": generation, "page_number": 2}).json()
    assert empty["text"] == "" and empty["start_char"] == empty["end_char"]
    last = client.get(url + "/text", params={"generation_id": generation, "page_number": 3}).json()
    assert last["text"].startswith("Second reading") and "<script>" in last["text"]
    assert last["start_char"] == first["pages"][2]["start_char"]
    assert client.get(url + "/text", params={"page_number": 4}).status_code == 416
    assert client.get(url + "/download").content == raw
    assert (
        client.get(base(tenant, tenant["other"]) + "/sources/" + source["id"] + "/text").status_code
        == 404
    )
    with tenant["engine"].connect() as conn:
        row = (
            conn.execute(select(source_generations).where(source_generations.c.id == generation))
            .mappings()
            .one()
        )
        assert row["pipeline_version"] == PDF_PIPELINE
        for page in first["pages"]:
            text = client.get(url + "/text", params={"page_number": page["page"]}).json()["text"]
            assert row["canonical_text"][page["start_char"] : page["end_char"]] == text
    remove(tenant, source)
    assert run(tenant)
    assert client.get(url + "/text", params={"generation_id": generation}).status_code == 404
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.id == generation)
            )
            == 0
        )


@pytest.mark.parametrize(
    "kind,code",
    [
        ("encrypted", "encrypted_pdf"),
        ("scanned", "ocr_required"),
        ("page_limit", "pdf_page_limit"),
        ("corrupt", "corrupt_pdf"),
        ("stream_limit", "pdf_resource_limit"),
    ],
)
def test_pdf_failure_is_durable_actionable_and_never_publishes(
    tenant: dict[str, Any], kind: str, code: str
) -> None:
    data = b"%PDF-1.7\ninvalid synthetic body" if kind == "corrupt" else unsupported_pdf(kind)
    source = upload_pdf(tenant, data)
    assert run(tenant)
    response = tenant["client"].get(base(tenant) + "/sources/" + source["id"])
    result = response.json()
    assert result["processing_state"] == "failed" and result["error_code"] == code
    assert result["error_message"] and not result["active_generation_id"]
    assert "invalid synthetic body" not in response.text
    assert not run(tenant)
    if code != "pdf_resource_limit":
        assert not result["can_retry"]
    assert (
        tenant["client"].get(base(tenant) + "/sources/" + source["id"] + "/download").content
        == data
    )


def probe(code: str) -> subprocess.CompletedProcess[bytes]:
    command = pdf.sandbox_command("fieldnotes-probe-" + uuid4().hex)
    return subprocess.run(command[:-1] + ["-c", code], capture_output=True, timeout=30)


def test_actual_container_boundary_denies_network_host_files_secrets_and_writes() -> None:
    code = """
import json, os, resource, socket
from pathlib import Path
assert os.getuid() == 65534
assert not any(key.startswith("FIELDNOTES_") for key in os.environ)
assert not Path("/var/run/docker.sock").exists()
assert not Path("/Users").exists()
assert Path("/sys/fs/cgroup/memory.max").read_text().strip() == "402653184"
assert Path("/sys/fs/cgroup/pids.max").read_text().strip() == "32"
assert resource.getrlimit(resource.RLIMIT_CPU) == (15, 15)
assert resource.getrlimit(resource.RLIMIT_CORE) == (0, 0)
assert not any(value for key, value in os.environ.items() if "proxy" in key.lower())
assert "NoNewPrivs:\\t1" in Path("/proc/self/status").read_text()
assert "CapEff:\\t0000000000000000" in Path("/proc/self/status").read_text()
try: Path("/parser/unauthorized").write_text("synthetic")
except OSError: pass
else: raise AssertionError("writable root")
try: socket.create_connection(("1.1.1.1", 443), timeout=1)
except OSError: pass
else: raise AssertionError("network escaped")
try:
    with open("/tmp/large", "wb") as file: file.write(b"x" * (17 * 1024 * 1024))
except OSError: pass
else: raise AssertionError("temporary quota escaped")
print(json.dumps({"isolated": True}))
"""
    result = probe(code)
    assert result.returncode == 0, result.stderr.decode()
    assert json.loads(result.stdout) == {"isolated": True}


def test_real_memory_limit_and_cpu_limit_terminate_container() -> None:
    memory = probe("x = bytearray(512 * 1024 * 1024)")
    assert memory.returncode in {1, 137}
    cpu = probe("while True: pass")
    assert cpu.returncode in {137, 152}


def test_actual_timeout_cancellation_output_bound_and_invalid_protocol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = pdf.sandbox_command
    snippets = [
        ("import signal,time; signal.alarm(1); time.sleep(10)", "extraction_timeout"),
        ("import time; time.sleep(10)", "cancelled"),
        ("import sys; sys.stdout.write('x' * 9000000)", "pdf_resource_limit"),
        ("print('{\\\"error\\\": []}')", "parser_output_invalid"),
    ]
    for code, expected in snippets:
        monkeypatch.setattr(
            pdf, "sandbox_command", lambda name, code=code: original(name)[:-1] + ["-c", code]
        )
        with pytest.raises(ParserFailure) as failure:
            pdf.extract_pdf(
                b"synthetic", lambda expected=expected: expected != "cancelled", 2_000_000
            )
        assert failure.value.code == expected
    result = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "label=fieldnotes.parser=pdf-v1"],
        capture_output=True,
        check=True,
    )
    assert not result.stdout.strip()


def test_pdf_heartbeat_stops_running_container_after_delete_and_cannot_publish(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    source = upload_pdf(tenant, research_pdf())
    original = pdf.sandbox_command
    started = threading.Event()

    def command(name: str) -> list[str]:
        started.set()
        return original(name)[:-1] + ["-c", "import time; time.sleep(20)"]

    monkeypatch.setattr(pdf, "sandbox_command", command)
    with ThreadPoolExecutor(max_workers=1) as pool:
        work = pool.submit(
            process_one, tenant["engine"], tenant["store"], tenant["settings"], tenant["workspace"]
        )
        assert started.wait(timeout=5)
        for _ in range(25):
            running = subprocess.run(
                [
                    "docker",
                    "ps",
                    "--filter",
                    "label=fieldnotes.parser_scope="
                    + pdf.database_scope(tenant["engine"].url.render_as_string(hide_password=True)),
                    "--format",
                    "{{.Names}}",
                ],
                capture_output=True,
                check=True,
            )
            if running.stdout.strip():
                break
            time.sleep(0.2)
        assert running.stdout.strip()
        remove(tenant, source)
        assert work.result(timeout=10)
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.source_id == source["id"])
            )
            == 0
        )
    assert run(tenant)


def test_unicode_page_offsets_are_after_normalization_and_limits_are_independent() -> None:
    result = pdf_result(
        ["Cafe\u0301 🌿 and enough readable source words.", "学習 second page and more evidence."]
    )
    assert result.text.startswith("Café 🌿")
    page = result.pages[1]
    assert result.text[page["start_char"] : page["end_char"]].startswith("学習")
    with pytest.raises(ParserFailure, match="pdf_text_limit"):
        pdf_result(["A readable but too long synthetic page"], 10)


def test_reaper_keeps_live_container_and_removes_never_started_expired_work(
    tenant: dict[str, Any],
) -> None:
    from datetime import timedelta

    from sqlalchemy import update

    from fieldnotes.ingestion.jobs import claim, reap_parsers
    from fieldnotes.ingestion.pdf_contract import PDF_IMAGE
    from fieldnotes.persistence.schema import now, source_jobs

    upload_pdf(tenant, research_pdf())
    lease = claim(tenant["engine"], tenant["workspace"])
    assert lease
    name = "fieldnotes-pdf-" + lease["lease_token"].replace("-", "")
    scope = pdf.database_scope(tenant["engine"].url.render_as_string(hide_password=True))
    try:
        subprocess.run(
            [
                "docker",
                "create",
                "--name",
                name,
                "--label",
                "fieldnotes.parser=pdf-v1",
                "--label",
                "fieldnotes.parser_scope=" + scope,
                PDF_IMAGE,
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        assert reap_parsers(tenant["engine"]) == 0
        with tenant["admin"].begin() as conn:
            conn.execute(
                update(source_jobs)
                .where(source_jobs.c.id == lease["id"])
                .values(lease_expires_at=now() - timedelta(seconds=1))
            )
        assert reap_parsers(tenant["engine"]) == 1
        assert subprocess.run(["docker", "inspect", name], capture_output=True).returncode != 0
    finally:
        pdf.discard_container(name)


def test_runtime_outage_never_falls_back_to_host_parser_and_recovers_durably(
    tenant: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import timedelta

    from sqlalchemy import update

    from fieldnotes.persistence.schema import now, source_jobs

    source = upload_pdf(tenant, research_pdf())
    original = pdf.check_runtime

    def unavailable() -> None:
        raise ParserFailure("parser_unavailable", True)

    monkeypatch.setattr(pdf, "check_runtime", unavailable)
    assert run(tenant)
    url = base(tenant) + "/sources/" + source["id"]
    failed = tenant["client"].get(url).json()
    assert failed["processing_state"] == "retry_wait"
    assert failed["error_code"] == "parser_unavailable" and failed["active_generation_id"] is None
    monkeypatch.setattr(pdf, "check_runtime", original)
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(source_jobs)
            .where(source_jobs.c.id == source["job_id"])
            .values(next_attempt_at=now() - timedelta(seconds=1))
        )
    assert run(tenant)
    assert tenant["client"].get(url).json()["active_generation_id"]
