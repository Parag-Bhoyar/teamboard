from tests.test_m2_board_search_concurrency import _setup_companies_and_project


def test_ai_meeting_notes_suggests_without_saving_and_enforces_roles(make_client):
    owner_a, member_a, viewer_a, owner_b, comp_a, _comp_b, proj_a, _proj_b = _setup_companies_and_project(
        make_client
    )
    cid = comp_a["id"]
    pid = proj_a["id"]
    endpoint = f"/api/companies/{cid}/projects/{pid}/ai/meeting-notes"

    notes = """
    Weekly Sync:
    - TODO: Fix login cookie expiration bug (urgent, due 2026-12-20)
    - Action: Add keyboard navigation tests for board columns
    - Review attachment MIME validation tomorrow
    """

    # Viewer and cross-company user cannot call AI endpoint
    assert viewer_a.post(endpoint, json={"notes": notes}).status_code == 403
    assert owner_b.post(endpoint, json={"notes": notes}).status_code == 403

    # Member gets structured suggestions, and NOTHING is saved yet
    res = member_a.post(endpoint, json={"notes": notes})
    assert res.status_code == 200, res.text
    data = res.json()
    assert len(data["suggestions"]) >= 3
    assert data["suggestions"][0]["priority"] == "urgent"
    assert data["suggestions"][0]["due_date"] == "2026-12-20"

    tasks_list = owner_a.get(f"/api/companies/{cid}/projects/{pid}/tasks").json()
    assert tasks_list["total"] == 0
