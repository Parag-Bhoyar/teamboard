from datetime import timedelta
from uuid import uuid4

from sqlalchemy import update

from app.models.company import Invite
from app.security import hash_token, utc_now


def signup_user(client, email: str, password: str = "StrongPass123!", display_name: str = "Test User"):
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert resp.status_code == 201, resp.text
    return resp


def test_auth_lifecycle_httponly_cookie_and_rate_limit(make_client, capsys):
    client = make_client()
    signup_res = signup_user(client, "alice@example.com", "SecretPass123!", "Alice")

    # Session cookie must be HttpOnly
    set_cookie = signup_res.headers.get("set-cookie", "")
    assert "teamboard_session=" in set_cookie
    assert "httponly" in set_cookie.lower()

    assert client.get("/api/auth/me").status_code == 200

    # Sign out clears session
    assert client.post("/api/auth/signout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    # Repeated failed sign-ins trigger rate limiting (5 failures -> 6th returns 429)
    for _ in range(5):
        r = client.post("/api/auth/signin", json={"email": "alice@example.com", "password": "wrong"})
        assert r.status_code == 401

    blocked = client.post("/api/auth/signin", json={"email": "alice@example.com", "password": "SecretPass123!"})
    assert blocked.status_code == 429

    # Password reset logs reset link to stdout and works once
    reset_req = client.post("/api/auth/password-reset/request", json={"email": "alice@example.com"})
    assert reset_req.status_code == 200
    captured = capsys.readouterr().out
    assert "[TeamBoard Password Reset]" in captured
    token = captured.strip().split("token=")[-1]

    confirm_res = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "NewStrongPassword99!"},
    )
    assert confirm_res.status_code == 200

    # Reusing the same reset token fails
    reuse_res = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "AnotherPassword99!"},
    )
    assert reuse_res.status_code == 400


def test_single_use_and_expiring_invites(make_client, db_session_factory):
    owner_client = make_client()
    member_client = make_client()
    other_client = make_client()

    signup_user(owner_client, "owner@acme.example.com", display_name="Owner")
    company = owner_client.post("/api/companies", json={"name": "Acme Corp"}).json()

    invite = owner_client.post(
        f"/api/companies/{company['id']}/invites",
        json={"role": "member"},
    ).json()
    token = invite["token"]

    preview = member_client.get(f"/api/invites/{token}")
    assert preview.status_code == 200
    assert preview.json()["valid"] is True

    signup_user(member_client, "bob@acme.example.com", display_name="Bob")
    accept1 = member_client.post(f"/api/invites/{token}/accept")
    assert accept1.status_code == 200
    assert accept1.json()["role"] == "member"

    # Second use of the same invite must fail
    signup_user(other_client, "charlie@acme.example.com", display_name="Charlie")
    accept2 = other_client.post(f"/api/invites/{token}/accept")
    assert accept2.status_code == 410

    # Expired invite must fail
    expired_invite = owner_client.post(
        f"/api/companies/{company['id']}/invites",
        json={"role": "viewer"},
    ).json()
    with db_session_factory() as db:
        db.execute(
            update(Invite)
            .where(Invite.token_hash == hash_token(expired_invite["token"]))
            .values(expires_at=utc_now() - timedelta(minutes=5))
        )
        db.commit()

    expired_preview = other_client.get(f"/api/invites/{expired_invite['token']}")
    assert expired_preview.json()["valid"] is False
    assert other_client.post(f"/api/invites/{expired_invite['token']}/accept").status_code == 410


def test_cross_tenant_isolation_and_viewer_cannot_mutate(make_client):
    owner_a = make_client()
    owner_b = make_client()
    viewer_a = make_client()

    signup_user(owner_a, "owner_a@compa.example.com", display_name="Owner A")
    comp_a = owner_a.post("/api/companies", json={"name": "Company A"}).json()

    signup_user(owner_b, "owner_b@compb.example.com", display_name="Owner B")
    comp_b = owner_b.post("/api/companies", json={"name": "Company B"}).json()
    owner_b_id = owner_b.get("/api/auth/me").json()["id"]

    # Invite viewer to Company A
    inv = owner_a.post(f"/api/companies/{comp_a['id']}/invites", json={"role": "viewer"}).json()
    signup_user(viewer_a, "viewer_a@compa.example.com", display_name="Viewer A")
    assert viewer_a.post(f"/api/invites/{inv['token']}/accept").status_code == 200
    viewer_a_id = viewer_a.get("/api/auth/me").json()["id"]

    # Company A user cannot read or change anything in Company B (every endpoint)
    comp_b_endpoints = [
        ("GET", f"/api/companies/{comp_b['id']}", None),
        ("GET", f"/api/companies/{comp_b['id']}/members", None),
        ("PATCH", f"/api/companies/{comp_b['id']}/members/{owner_b_id}", {"role": "viewer"}),
        ("DELETE", f"/api/companies/{comp_b['id']}/members/{owner_b_id}", None),
        ("POST", f"/api/companies/{comp_b['id']}/invites", {"role": "member"}),
        ("GET", f"/api/companies/{comp_b['id']}/invites", None),
        ("GET", f"/api/companies/{uuid4()}", None),
    ]
    for method, url, payload in comp_b_endpoints:
        res = owner_a.request(method, url, json=payload)
        assert res.status_code == 403, f"Expected 403 for {method} {url}, got {res.status_code}"

    # Viewer cannot mutate anything in Company A, even calling the API directly
    viewer_mutations = [
        ("POST", f"/api/companies/{comp_a['id']}/invites", {"role": "member"}),
        ("PATCH", f"/api/companies/{comp_a['id']}/members/{viewer_a_id}", {"role": "owner"}),
        ("DELETE", f"/api/companies/{comp_a['id']}/members/{viewer_a_id}", None),
    ]
    for method, url, payload in viewer_mutations:
        res = viewer_a.request(method, url, json=payload)
        assert res.status_code == 403, f"Expected 403 for viewer {method} {url}, got {res.status_code}"
