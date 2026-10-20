"""Real PostgreSQL checks for password isolation, invitation replay and private keys."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, insert, select, update

from fieldnotes.api.main import create_app
from fieldnotes.domain import accounts, answers, lifecycle
from fieldnotes.persistence import schema as s
from fieldnotes.retrieval.indexing import index_one
from tests.test_groq_answers import output
from tests.test_lifecycle import drain
from tests.test_search import new_note

PASSWORD = "Synthetic passphrase for tests 42"
KEY = "gsk_" + "synthetic" * 5


@pytest.fixture
def protected(tenant: Any, tmp_path: Any) -> Iterator[Any]:
    t = tenant
    master = tmp_path / "cipher-key"
    master.write_bytes(Fernet.generate_key())
    master.chmod(0o600)
    config = t["settings"].model_copy(
        update={
            "password_auth_enabled": True,
            "contact_email": "owner@example.test",
            "credential_encryption_key_file": master,
            "answer_backend": "groq",
            "groq_api_key": SecretStr("shared-must-not-be-used"),
        }
    )
    emails = [s.uid() + "@example.test", s.uid() + "@example.test"]
    with t["admin"].begin() as conn:
        for user, email, admin in [
            (t["user"], emails[0], True),
            (t["other_user"], emails[1], False),
        ]:
            conn.execute(
                insert(s.password_accounts).values(
                    user_id=user,
                    email=email,
                    password_hash=accounts.password_hash(PASSWORD),
                    is_admin=admin,
                )
            )
    app = create_app(config)
    with TestClient(app, headers={"Origin": config.origin}, client=(s.uid(), 1234)) as client:
        client.cookies.set("fieldnotes_session", t["cookie"])
        context = t | {"client": client, "settings": config, "emails": emails, "extra": []}
        yield context
    app.state.engine.dispose()
    # Erase only disposable identities created by these tests; never reset a real tenant.
    for user, space in context["extra"]:
        with t["admin"].begin() as conn:
            name = conn.scalar(select(s.workspaces.c.name).where(s.workspaces.c.id == space))
            lifecycle.erase_workspace(conn, user, space, name)
        drain(context | {"workspace": space})
        with t["admin"].begin() as conn:
            for table in reversed(s.metadata.sorted_tables):
                if "workspace_id" in table.c:
                    conn.execute(delete(table).where(table.c.workspace_id == space))
            conn.execute(delete(s.sessions).where(s.sessions.c.user_id == user))
            conn.execute(delete(s.workspaces).where(s.workspaces.c.id == space))
            conn.execute(delete(s.users).where(s.users.c.id == user))


def endpoint(t: Any, suffix: str) -> str:
    return "/api/v1/workspaces/" + t["workspace"] + suffix


def login_client(t: Any, email: str, password: str = PASSWORD) -> TestClient:
    app = create_app(t["settings"])
    client = TestClient(app, headers={"Origin": t["settings"].origin}, client=(s.uid(), 1234))
    result = client.post("/api/v1/auth/password", json={"email": email, "password": password})
    assert result.status_code == 200
    return client


def test_password_login_origin_rotation_and_no_local_bypass(protected: Any) -> None:
    t = protected
    c = t["client"]
    assert c.get("/api/v1/auth/config").json()["local_login"] is False
    assert c.post("/api/v1/auth/local").status_code == 404
    assert (
        c.post(
            "/api/v1/auth/password",
            json={"email": t["emails"][0], "password": PASSWORD},
            headers={"Origin": "https://wrong.invalid"},
        ).status_code
        == 403
    )
    for email, password in [
        (t["emails"][0], "wrong password here"),
        ("missing@example.test", PASSWORD),
    ]:
        bad = c.post("/api/v1/auth/password", json={"email": email, "password": password})
        assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    second = login_client(t, t["emails"][0])
    assert second.get("/api/v1/me").status_code == 200
    changed = c.put(
        "/api/v1/account/password",
        json={"current_password": PASSWORD, "new_password": PASSWORD + " changed"},
    )
    assert changed.status_code == 200
    assert second.get("/api/v1/me").status_code == 401
    assert (
        c.post(
            "/api/v1/auth/password", json={"email": t["emails"][0], "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        c.post(
            "/api/v1/auth/password",
            json={"email": t["emails"][0], "password": PASSWORD + " changed"},
        ).status_code
        == 200
    )
    with t["engine"].connect() as conn:
        hashed = conn.scalar(
            select(s.password_accounts.c.password_hash).where(
                s.password_accounts.c.user_id == t["user"]
            )
        )
        assert hashed.startswith("scrypt-v1$") and PASSWORD not in hashed
    second.close()
    second.app.state.engine.dispose()


def test_invitation_single_use_creates_private_workspace_and_owner_cannot_read_it(
    protected: Any,
) -> None:
    t = protected
    c = t["client"]
    new_note(t, "Owner secret", "Must stay in owner's workspace")
    email = s.uid() + "@example.test"
    invited = c.post("/api/v1/admin/invitations", json={"email": email})
    assert invited.status_code == 201
    token = invited.json()["invitation_url"].split("#token=")[1]
    app = create_app(t["settings"])

    def redeem() -> int:
        with TestClient(
            app, headers={"Origin": t["settings"].origin}, client=(s.uid(), 1234)
        ) as guest:
            return guest.post(
                "/api/v1/auth/accept-invitation", json={"token": token, "password": PASSWORD}
            ).status_code

    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(lambda _: redeem(), range(2)))
    assert sorted(results) == [200, 401]
    member = login_client(t, email)
    me = member.get("/api/v1/me").json()
    space = me["workspaces"][0]["id"]
    t["extra"].append((me["id"], space))
    assert space != t["workspace"]
    assert member.get("/api/v1/workspaces/" + space + "/notes").json()["items"] == []
    assert c.get("/api/v1/workspaces/" + space + "/notes").status_code == 404
    for suffix in ["/notes", "/sources", "/settings", "/exports", "/answers"]:
        assert member.get(endpoint(t, suffix)).status_code == 404
    assert member.post(endpoint(t, "/search"), json={"query": "Owner"}).status_code == 404
    assert member.get("/api/v1/admin/access").status_code == 403
    assert (
        member.post("/api/v1/admin/invitations", json={"email": "someone@example.test"}).status_code
        == 403
    )
    assert (
        member.get("/api/v1/workspaces/" + space + "/settings").json()["answers"]["provider_id"]
        is None
    )
    assert c.delete("/api/v1/admin/accounts/" + me["id"]).status_code == 204
    assert member.get("/api/v1/me").status_code == 401
    assert (
        member.post(
            "/api/v1/auth/password", json={"email": email, "password": PASSWORD}
        ).status_code
        == 401
    )
    member.close()
    member.app.state.engine.dispose()
    app.state.engine.dispose()
    # Restore the disposable member only to allow the fixture's ordinary cleanup service.
    with t["admin"].begin() as conn:
        conn.execute(
            update(s.memberships).where(s.memberships.c.user_id == me["id"]).values(status="active")
        )


def test_invitation_revocation_expiry_recent_auth_and_rate_limits(protected: Any) -> None:
    t = protected
    c = t["client"]
    invite = c.post("/api/v1/admin/invitations", json={"email": s.uid() + "@example.test"}).json()
    assert c.delete("/api/v1/admin/invitations/" + invite["id"]).status_code == 204
    token = invite["invitation_url"].split("#token=")[1]
    assert (
        c.post(
            "/api/v1/auth/accept-invitation", json={"token": token, "password": PASSWORD}
        ).status_code
        == 401
    )
    invite = c.post("/api/v1/admin/invitations", json={"email": s.uid() + "@example.test"}).json()
    with t["admin"].begin() as conn:
        conn.execute(
            update(s.access_invitations)
            .where(s.access_invitations.c.id == invite["id"])
            .values(expires_at=s.now() - timedelta(seconds=1))
        )
    assert (
        c.post(
            "/api/v1/auth/accept-invitation",
            json={"token": invite["invitation_url"].split("#token=")[1], "password": PASSWORD},
        ).status_code
        == 401
    )
    with t["admin"].begin() as conn:
        conn.execute(
            update(s.sessions)
            .where(s.sessions.c.id == t["sid"])
            .values(authenticated_at=s.now() - timedelta(minutes=20))
        )
    assert c.put("/api/v1/account/groq-key", json={"key": KEY}).status_code == 401
    assert (
        c.post("/api/v1/admin/invitations", json={"email": "selected@example.test"}).status_code
        == 401
    )
    for _ in range(12):
        result = c.post(
            "/api/v1/auth/password", json={"email": "unknown@example.test", "password": PASSWORD}
        )
    assert result.status_code == 429
    with t["engine"].connect() as conn:
        stored = conn.execute(select(s.access_invitations)).mappings().all()
        assert all(token not in str(row) for row in stored)


def test_per_user_encrypted_keys_never_fall_back_and_worker_uses_only_actor_key(
    protected: Any, monkeypatch: Any
) -> None:
    t = protected
    c = t["client"]
    assert c.get(endpoint(t, "/settings")).json()["answers"]["provider_id"] is None
    response = c.put("/api/v1/account/groq-key", json={"key": KEY})
    assert response.status_code == 200 and KEY not in response.text
    with t["engine"].connect() as conn:
        row = (
            conn.execute(
                select(s.user_provider_keys).where(s.user_provider_keys.c.user_id == t["user"])
            )
            .mappings()
            .one()
        )
        assert KEY not in row["encrypted_key"]
        assert (
            accounts.scoped_config(conn, t["user"], t["settings"]).groq_api_key.get_secret_value()
            == KEY
        )
        assert not accounts.scoped_config(
            conn, t["other_user"], t["settings"]
        ).groq_api_key.get_secret_value()
    note = new_note(t, "Lease", "Synthetic lease evidence.")
    index_one(t["engine"], "note", t["workspace"])
    handle = c.post(endpoint(t, "/search"), json={"query": "lease"}).json()["items"][0]
    provider = c.get(endpoint(t, "/settings")).json()["answers"]["provider_id"]
    run = c.post(
        endpoint(t, "/answers"),
        headers={"Idempotency-Key": "personal-answer"},
        json={
            "question": "What does the lease evidence say?",
            "evidence": [{k: handle[k] for k in ("target_type", "evidence_id")}],
            "consent": True,
            "provider_id": provider,
        },
    )
    assert run.status_code == 202
    seen = []

    def generate(packet: Any, config: Any, active: Any) -> Any:
        seen.append(config.groq_api_key.get_secret_value())
        assert active()
        return {"output": output(), "input_tokens": 120, "output_tokens": 40}

    monkeypatch.setattr(answers.answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    assert seen == [KEY]
    assert c.get(endpoint(t, "/answers/") + run.json()["id"]).json()["status"] == "complete"
    # Key rotation fences existing consent and cancels queued work.
    payload = {
        "question": "What does the lease evidence say?",
        "evidence": [{k: handle[k] for k in ("target_type", "evidence_id")}],
        "consent": True,
        "provider_id": provider,
    }
    queued = c.post(
        endpoint(t, "/answers"), headers={"Idempotency-Key": "queued-key-change"}, json=payload
    ).json()
    assert c.put("/api/v1/account/groq-key", json={"key": KEY + "new"}).status_code == 200
    assert c.get(endpoint(t, "/answers/") + queued["id"]).json()["status"] == "cancelled"
    assert (
        c.post(
            endpoint(t, "/answers"), headers={"Idempotency-Key": "stale-consent"}, json=payload
        ).status_code
        == 409
    )
    assert c.delete("/api/v1/account/groq-key").status_code == 200
    assert c.get(endpoint(t, "/settings")).json()["answers"]["provider_id"] is None
    assert (
        c.put("/api/v1/account/groq-key", json={"key": "bad key contains spaces"}).status_code
        == 422
    )
    assert note["id"]


def test_guest_preview_is_separate_bounded_and_eventually_erased(protected: Any) -> None:
    t = protected
    app = create_app(t["settings"])
    with TestClient(app, headers={"Origin": t["settings"].origin}, client=(s.uid(), 1234)) as guest:
        assert guest.post("/api/v1/auth/guest").status_code == 200
        me = guest.get("/api/v1/me").json()
        space = me["workspaces"][0]["id"]
        t["extra"].append((me["id"], space))
        path = "/api/v1/workspaces/" + space
        assert guest.get(path + "/notes").json()["items"]
        note = guest.get(path + "/notes").json()["items"][0]
        oversized = guest.put(
            path + "/notes/" + note["id"],
            headers={"If-Match": f'"{note["revision_id"]}"'},
            json={"title": note["title"], "markdown_body": "x" * 20001},
        )
        assert (
            oversized.status_code == 403
            and oversized.json()["error"]["code"] == "guest_write_limit"
        )
        assert guest.get(endpoint(t, "/notes")).status_code == 404
        for i in range(3):
            created = guest.post(
                path + "/notes",
                headers={"Idempotency-Key": str(i)},
                json={"title": "Private preview note", "markdown_body": "Fictional"},
            )
            assert created.status_code == (201 if i < 2 else 403)
        assert guest.put("/api/v1/account/groq-key", json={"key": KEY}).status_code == 403
        assert (
            guest.post(
                path + "/exports",
                json={"consent": True},
                headers={"Idempotency-Key": "guest-export"},
            ).status_code
            == 403
        )
        assert (
            guest.post(path + "/erase", json={"confirmation": "Your private preview"}).status_code
            == 403
        )
        with t["admin"].begin() as conn:
            conn.execute(
                update(s.guest_access)
                .where(s.guest_access.c.user_id == me["id"])
                .values(expires_at=s.now() - timedelta(seconds=1))
            )
        assert guest.get(path + "/notes").status_code == 401
        assert accounts.expire_guest(t["engine"])
        drain(t | {"workspace": space})
        with t["engine"].connect() as conn:
            assert conn.scalar(
                select(s.workspace_erasures.c.completed_at).where(
                    s.workspace_erasures.c.workspace_id == space
                )
            )
            assert not conn.scalar(
                select(s.revisions.c.id).where(s.revisions.c.workspace_id == space).limit(1)
            )
    app.state.engine.dispose()


def test_owner_setup_binds_existing_library_and_invalidates_unprotected_sessions(
    protected: Any,
) -> None:
    t = protected
    note = new_note(t, "Preserve owner library", "This pre-dates password activation.")
    with t["admin"].begin() as conn:
        conn.execute(delete(s.password_accounts).where(s.password_accounts.c.user_id == t["user"]))
        invite = accounts.invitation(conn, t["emails"][0], None, t["user"], bootstrap=True)
    assert t["client"].get(endpoint(t, "/notes")).status_code == 401
    accepted = t["client"].post(
        "/api/v1/auth/accept-invitation", json={"token": invite["token"], "password": PASSWORD}
    )
    assert accepted.status_code == 200
    assert t["client"].get("/api/v1/me").json()["id"] == t["user"]
    assert (
        t["client"].get(endpoint(t, "/notes/") + note["id"]).json()["markdown_body"]
        == "This pre-dates password activation."
    )
    assert t["client"].get("/api/v1/account/access").json()["admin"]
    assert (
        t["client"]
        .post(
            "/api/v1/auth/accept-invitation", json={"token": invite["token"], "password": PASSWORD}
        )
        .status_code
        == 401
    )


def test_key_binding_and_removal_during_inference_fence_publication(
    protected: Any, monkeypatch: Any
) -> None:
    t = protected
    c = t["client"]
    c.put("/api/v1/account/groq-key", json={"key": KEY}).raise_for_status()
    with t["admin"].begin() as conn:
        encrypted = conn.scalar(
            select(s.user_provider_keys.c.encrypted_key).where(
                s.user_provider_keys.c.user_id == t["user"]
            )
        )
        conn.execute(
            insert(s.user_provider_keys).values(
                user_id=t["other_user"],
                provider="groq",
                encrypted_key=encrypted,
                revision_id=s.uid(),
                updated_at=s.now(),
            )
        )
    with t["engine"].connect() as conn:
        assert (
            accounts.scoped_config(
                conn, t["other_user"], t["settings"]
            ).groq_api_key.get_secret_value()
            == ""
        )
    new_note(t, "Lease", "Synthetic lease evidence.")
    index_one(t["engine"], "note", t["workspace"])
    hit = c.post(endpoint(t, "/search"), json={"query": "lease"}).json()["items"][0]
    provider = c.get(endpoint(t, "/settings")).json()["answers"]["provider_id"]
    run = c.post(
        endpoint(t, "/answers"),
        headers={"Idempotency-Key": "running-key-change"},
        json={
            "question": "What does the evidence say?",
            "evidence": [{k: hit[k] for k in ("target_type", "evidence_id")}],
            "consent": True,
            "provider_id": provider,
        },
    )
    assert run.status_code == 202

    def generate(packet: Any, config: Any, active: Any) -> Any:
        assert active()
        assert c.delete("/api/v1/account/groq-key").status_code == 200
        assert not active()
        return {"output": output(), "input_tokens": 120, "output_tokens": 40}

    monkeypatch.setattr(answers.answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    saved = c.get(endpoint(t, "/answers/") + run.json()["id"]).json()
    assert saved["status"] == "cancelled" and saved["output"] is None


def test_access_restore_preserves_password_and_invitations_cannot_reset_accounts(
    protected: Any,
) -> None:
    t = protected
    c = t["client"]
    target = t["other_user"]
    with t["engine"].connect() as conn:
        old_hash = conn.scalar(
            select(s.password_accounts.c.password_hash).where(
                s.password_accounts.c.user_id == target
            )
        )
    assert c.delete("/api/v1/admin/accounts/" + target).status_code == 204
    assert c.post("/api/v1/admin/invitations", json={"email": t["emails"][1]}).status_code == 409
    with t["admin"].begin() as conn:
        crafted = accounts.invitation(conn, t["emails"][1], t["user"], target)
    assert (
        c.post(
            "/api/v1/auth/accept-invitation",
            json={"token": crafted["token"], "password": "Administrator cannot choose this"},
        ).status_code
        == 409
    )
    assert c.post("/api/v1/admin/accounts/" + target + "/restore").status_code == 204
    with t["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(s.password_accounts.c.password_hash).where(
                    s.password_accounts.c.user_id == target
                )
            )
            == old_hash
        )
    member = login_client(t, t["emails"][1])
    assert member.get(endpoint(t, "/notes")).status_code == 404
    assert c.get("/api/v1/workspaces/" + t["other"] + "/notes").status_code == 404
    member.close()
    member.app.state.engine.dispose()
