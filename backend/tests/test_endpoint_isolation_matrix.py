from fastapi.routing import APIRoute

from app.main import app
from tests.test_m2_board_search_concurrency import _setup_companies_and_project


def test_every_company_endpoint_enforces_isolation_and_viewer_readonly(make_client):
    """Introspect every FastAPI route under /api/companies/{company_id} and prove:
    1. Company A user cannot read or mutate Company B resources (HTTP 403).
    2. Company A user cannot access Company B nested IDs under Company A's company_id (403/404).
    3. Company A viewer cannot mutate any resource (HTTP 403).
    """
    owner_a, _member_a, viewer_a, owner_b, comp_a, comp_b, proj_a, proj_b = _setup_companies_and_project(
        make_client
    )
    cid_a, pid_a = comp_a["id"], proj_a["id"]
    cid_b, pid_b = comp_b["id"], proj_b["id"]

    task_a = owner_a.post(
        f"/api/companies/{cid_a}/projects/{pid_a}/tasks",
        json={"title": "A Task"},
    ).json()
    task_b = owner_b.post(
        f"/api/companies/{cid_b}/projects/{pid_b}/tasks",
        json={"title": "B Task"},
    ).json()
    att_a = owner_a.post(
        f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_a['id']}/attachments",
        files={"file": ("a.txt", b"hello", "text/plain")},
    ).json()
    att_b = owner_b.post(
        f"/api/companies/{cid_b}/projects/{pid_b}/tasks/{task_b['id']}/attachments",
        files={"file": ("b.txt", b"secret", "text/plain")},
    ).json()
    owner_b_id = owner_b.get("/api/auth/me").json()["id"]
    viewer_a_id = viewer_a.get("/api/auth/me").json()["id"]

    subs_b = {
        "company_id": cid_b,
        "project_id": pid_b,
        "task_id": task_b["id"],
        "attachment_id": att_b["id"],
        "member_user_id": owner_b_id,
    }
    subs_mixed = {
        "company_id": cid_a,
        "project_id": pid_b,
        "task_id": task_b["id"],
        "attachment_id": att_b["id"],
        "member_user_id": owner_b_id,
    }
    subs_a = {
        "company_id": cid_a,
        "project_id": pid_a,
        "task_id": task_a["id"],
        "attachment_id": att_a["id"],
        "member_user_id": viewer_a_id,
    }

    company_routes = [
        route
        for route in app.routes
        if isinstance(route, APIRoute) and route.path.startswith("/api/companies/{company_id}")
    ]
    assert len(company_routes) >= 15

    for route in company_routes:
        url_b = route.path.format(**subs_b)
        url_mixed = route.path.format(**subs_mixed)
        url_a = route.path.format(**subs_a)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            # 1. Cross-tenant: Company A user targeting Company B
            res_cross = owner_a.request(method, url_b)
            assert res_cross.status_code == 403, (
                f"Cross-tenant leak on {method} {route.path}: got {res_cross.status_code}"
            )

            # 2. Mixed-ID tampering: Company A company_id + Company B nested resource IDs
            if url_mixed != url_a:
                res_mixed = owner_a.request(method, url_mixed)
                assert res_mixed.status_code in (400, 403, 404, 422), (
                    f"Mixed-ID leak on {method} {route.path}: got {res_mixed.status_code}"
                )

            # 3. Viewer cannot mutate anything in their own company
            if method in {"POST", "PUT", "PATCH", "DELETE"}:
                res_viewer = viewer_a.request(method, url_a)
                assert res_viewer.status_code == 403, (
                    f"Viewer mutation allowed on {method} {route.path}: got {res_viewer.status_code}"
                )

    # 4. Also prove moving Company A's task into Company B's column is rejected
    bad_move = owner_a.post(
        f"/api/companies/{cid_a}/projects/{pid_a}/tasks/{task_a['id']}/move",
        json={"version": task_a["version"], "target_column_id": proj_b["columns"][0]["id"]},
    )
    assert bad_move.status_code == 404
