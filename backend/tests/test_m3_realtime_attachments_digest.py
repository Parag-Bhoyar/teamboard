from datetime import date, timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from app.services.digest_worker import run_digest_cycle
from tests.test_m1_auth_and_isolation import signup_user
from tests.test_m2_board_search_concurrency import _setup_companies_and_project


def test_realtime_ws_catchup_and_immediate_removal_eviction(make_client):
    owner_a, member_a, _viewer_a, _owner_b, comp_a, _comp_b, proj_a, _proj_b = _setup_companies_and_project(
        make_client
    )
    cid = comp_a["id"]
    pid = proj_a["id"]
    member_id = member_a.get("/api/auth/me").json()["id"]

    # Member connects via WebSocket
    with member_a.websocket_connect(f"/api/companies/{cid}/projects/{pid}/ws") as ws:
        created = owner_a.post(
            f"/api/companies/{cid}/projects/{pid}/tasks",
            json={"title": "Live Update Task"},
        ).json()

        msg = ws.receive_json()
        assert msg["event_type"] == "task.created"
        assert msg["payload"]["task"]["id"] == created["id"]
        last_seq = msg["seq"]

        # Removing member must immediately close their live WebSocket with code 4003
        del_res = owner_a.delete(f"/api/companies/{cid}/members/{member_id}")
        assert del_res.status_code == 204

        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_text()
        assert exc_info.value.code == 4003

    # Removed member cannot reconnect or fetch missed events
    assert member_a.get(f"/api/companies/{cid}/projects/{pid}/events?since_seq={last_seq}").status_code == 403

    # Owner creates another task while disconnected, then catches up via since_seq
    owner_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks",
        json={"title": "Missed While Offline"},
    )
    missed = owner_a.get(f"/api/companies/{cid}/projects/{pid}/events?since_seq={last_seq}").json()
    assert len(missed) == 1
    assert missed[0]["event_type"] == "task.created"
    assert missed[0]["payload"]["task"]["title"] == "Missed While Offline"


def test_digest_worker_never_sends_twice(make_client, db_session_factory, capsys):
    owner_a, member_a, _viewer_a, _owner_b, comp_a, _comp_b, proj_a, _proj_b = _setup_companies_and_project(
        make_client
    )
    cid = comp_a["id"]
    pid = proj_a["id"]
    member_id = member_a.get("/api/auth/me").json()["id"]

    owner_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks",
        json={
            "title": "Due Today Task",
            "assignee_id": member_id,
            "due_date": date.today().isoformat(),
        },
    )

    with db_session_factory() as db:
        first_sent = run_digest_cycle(db, target_date=date.today())
        assert first_sent == 1
        second_sent = run_digest_cycle(db, target_date=date.today())
        assert second_sent == 0

    out = capsys.readouterr().out
    assert out.count("[TeamBoard Digest]") == 1


def test_attachments_validation_and_company_isolation(make_client, test_settings):
    owner_a, _member_a, viewer_a, owner_b, comp_a, _comp_b, proj_a, _proj_b = _setup_companies_and_project(
        make_client
    )
    cid_a = comp_a["id"]
    pid_a = proj_a["id"]
    task_a = owner_a.post(
        f"/api/companies/{cid_a}/projects/{pid_a}/tasks",
        json={"title": "Attachment Task"},
    ).json()
    tid = task_a["id"]
    base_url = f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{tid}/attachments"

    # Disallowed content type rejected
    bad_type = owner_a.post(
        base_url,
        files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert bad_type.status_code == 415

    # Spoofed magic bytes rejected
    spoofed = owner_a.post(
        base_url,
        files={"file": ("fake.png", b"NOT_A_PNG", "image/png")},
    )
    assert spoofed.status_code == 400

    # Oversized file rejected (max_attachment_bytes)
    oversized = owner_a.post(
        base_url,
        files={"file": ("big.txt", b"a" * (test_settings.max_attachment_bytes + 10), "text/plain")},
    )
    assert oversized.status_code == 413

    # Viewer cannot upload
    viewer_upload = viewer_a.post(
        base_url,
        files={"file": ("notes.txt", b"viewer upload", "text/plain")},
    )
    assert viewer_upload.status_code == 403

    # Valid upload succeeds
    valid_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    uploaded = owner_a.post(
        base_url,
        files={"file": ("diagram.png", valid_png, "image/png")},
    )
    assert uploaded.status_code == 201
    att_id = uploaded.json()["id"]

    # Same-company member/viewer can download; Company B owner cannot
    assert viewer_a.get(f"{base_url}/{att_id}/download").status_code == 200
    assert owner_b.get(f"{base_url}/{att_id}/download").status_code == 403
    assert owner_b.get(base_url).status_code == 403
