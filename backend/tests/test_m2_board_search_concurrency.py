from datetime import date, timedelta
from uuid import uuid4

from tests.test_m1_auth_and_isolation import signup_user


def _setup_companies_and_project(make_client):
    owner_a = make_client()
    member_a = make_client()
    viewer_a = make_client()
    owner_b = make_client()

    signup_user(owner_a, "m2_owner_a@compa.example.com", display_name="Owner A")
    comp_a = owner_a.post("/api/companies", json={"name": "Comp A"}).json()

    inv_member = owner_a.post(f"/api/companies/{comp_a['id']}/invites", json={"role": "member"}).json()
    signup_user(member_a, "m2_member_a@compa.example.com", display_name="Member A")
    member_a.post(f"/api/invites/{inv_member['token']}/accept")

    inv_viewer = owner_a.post(f"/api/companies/{comp_a['id']}/invites", json={"role": "viewer"}).json()
    signup_user(viewer_a, "m2_viewer_a@compa.example.com", display_name="Viewer A")
    viewer_a.post(f"/api/invites/{inv_viewer['token']}/accept")

    signup_user(owner_b, "m2_owner_b@compb.example.com", display_name="Owner B")
    comp_b = owner_b.post("/api/companies", json={"name": "Comp B"}).json()

    proj_a = owner_a.post(
        f"/api/companies/{comp_a['id']}/projects",
        json={"name": "Alpha Launch", "description": "Core roadmap"},
    ).json()
    proj_b = owner_b.post(
        f"/api/companies/{comp_b['id']}/projects",
        json={"name": "Secret Beta", "description": "Private"},
    ).json()

    return owner_a, member_a, viewer_a, owner_b, comp_a, comp_b, proj_a, proj_b


def test_task_lifecycle_move_pagination_comments_activity_and_xss(make_client):
    owner_a, member_a, _viewer_a, _owner_b, comp_a, _comp_b, proj_a, _proj_b = _setup_companies_and_project(
        make_client
    )
    cid = comp_a["id"]
    pid = proj_a["id"]
    todo_col = proj_a["columns"][0]["id"]
    in_prog_col = proj_a["columns"][1]["id"]

    xss_payload = "<script>window.__xss_ran = true;</script>Review auth docs"
    t1 = member_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks",
        json={
            "column_id": todo_col,
            "title": "Task One",
            "description": xss_payload,
            "priority": "high",
            "due_date": (date.today() + timedelta(days=2)).isoformat(),
        },
    )
    assert t1.status_code == 201, t1.text
    t1_data = t1.json()
    assert t1_data["description"] == xss_payload

    t2 = member_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks",
        json={"column_id": todo_col, "title": "Task Two", "priority": "low"},
    ).json()

    # Move Task Two above Task One in In Progress column
    moved = member_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks/{t2['id']}/move",
        json={"version": t2["version"], "target_column_id": in_prog_col},
    )
    assert moved.status_code == 200
    assert moved.json()["column_id"] == in_prog_col
    assert moved.json()["version"] == 2

    # Pagination & search
    listed = owner_a.get(
        f"/api/companies/{cid}/projects/{pid}/tasks?q=auth&priority=high&page=1&page_size=1"
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == t1_data["id"]

    # Comments + Activity log
    comment = member_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks/{t1_data['id']}/comments",
        json={"body": "Looks good!"},
    )
    assert comment.status_code == 201
    activity = owner_a.get(
        f"/api/companies/{cid}/projects/{pid}/tasks/{t1_data['id']}/activity?page=1&page_size=10"
    )
    assert activity.status_code == 200
    actions = [a["action"] for a in activity.json()["items"]]
    assert "task.created" in actions
    assert "comment.added" in actions


def test_optimistic_concurrency_conflict_warning(make_client):
    owner_a, member_a, _viewer_a, _owner_b, comp_a, _comp_b, proj_a, _proj_b = _setup_companies_and_project(
        make_client
    )
    cid = comp_a["id"]
    pid = proj_a["id"]

    task = owner_a.post(
        f"/api/companies/{cid}/projects/{pid}/tasks",
        json={"title": "Shared Spec", "description": "v1"},
    ).json()

    # First user saves cleanly
    first_edit = owner_a.patch(
        f"/api/companies/{cid}/projects/{pid}/tasks/{task['id']}",
        json={"version": task["version"], "title": "Shared Spec (Owner Edit)"},
    )
    assert first_edit.status_code == 200
    assert first_edit.json()["version"] == 2

    # Second user tries to save with stale version 1 -> must get 409 Conflict with current server task
    second_edit = member_a.patch(
        f"/api/companies/{cid}/projects/{pid}/tasks/{task['id']}",
        json={"version": 1, "title": "Shared Spec (Member Stale Edit)"},
    )
    assert second_edit.status_code == 409
    detail = second_edit.json()["detail"]
    assert detail["current_task"]["version"] == 2
    assert detail["current_task"]["title"] == "Shared Spec (Owner Edit)"


def test_m2_cross_tenant_and_viewer_permissions(make_client):
    owner_a, _member_a, viewer_a, owner_b, comp_a, comp_b, proj_a, proj_b = _setup_companies_and_project(
        make_client
    )
    cid_a, pid_a = comp_a["id"], proj_a["id"]
    cid_b, pid_b = comp_b["id"], proj_b["id"]

    task_b = owner_b.post(
        f"/api/companies/{cid_b}/projects/{pid_b}/tasks",
        json={"title": "Comp B Secret Task"},
    ).json()
    task_a = owner_a.post(
        f"/api/companies/{cid_a}/projects/{pid_a}/tasks",
        json={"title": "Comp A Task"},
    ).json()

    # Company A owner cannot read or edit Company B projects/tasks, even mixing Comp A ID + Comp B task ID
    for method, url, payload in [
        ("GET", f"/api/companies/{cid_b}/projects", None),
        ("POST", f"/api/companies/{cid_b}/projects", {"name": "Hack"}),
        ("GET", f"/api/companies/{cid_b}/projects/{pid_b}/tasks", None),
        ("GET", f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_b['id']}", None),
        ("GET", f"/api/companies/{cid_a}/projects/{pid_b}/tasks", None),
        ("POST", f"/api/companies/{cid_b}/projects/{pid_b}/tasks", {"title": "Hack"}),
        ("PATCH", f"/api/companies/{cid_b}/projects/{pid_b}/tasks/{task_b['id']}", {"version": 1, "title": "X"}),
        ("POST", f"/api/companies/{cid_b}/projects/{pid_b}/tasks/{task_b['id']}/comments", {"body": "X"}),
    ]:
        res = owner_a.request(method, url, json=payload)
        assert res.status_code in (403, 404), f"Expected 403/404 for {method} {url}, got {res.status_code}"

    # Viewer in Company A can read, but CANNOT mutate any M2 endpoint
    assert viewer_a.get(f"/api/companies/{cid_a}/projects/{pid_a}/tasks").status_code == 200
    for method, url, payload in [
        ("POST", f"/api/companies/{cid_a}/projects", {"name": "Viewer Project"}),
        ("POST", f"/api/companies/{cid_a}/projects/{pid_a}/columns", {"name": "Viewer Col"}),
        ("POST", f"/api/companies/{cid_a}/projects/{pid_a}/tasks", {"title": "Viewer Task"}),
        ("PATCH", f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_a['id']}", {"version": 1, "title": "H"}),
        (
            "POST",
            f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_a['id']}/move",
            {"version": 1, "target_column_id": proj_a["columns"][1]["id"]},
        ),
        ("DELETE", f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_a['id']}", None),
        ("POST", f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_a['id']}/comments", {"body": "Hi"}),
    ]:
        res = viewer_a.request(method, url, json=payload)
        assert res.status_code == 403, f"Expected 403 for viewer {method} {url}, got {res.status_code}"

    # Cross-company assignee must be rejected
    owner_b_id = owner_b.get("/api/auth/me").json()["id"]
    bad_assign = owner_a.post(
        f"/api/companies/{cid_a}/projects/{pid_a}/tasks",
        json={"title": "Leak", "assignee_id": owner_b_id},
    )
    assert bad_assign.status_code == 400
