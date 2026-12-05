from tests.test_api import client, seeded  # noqa: F401


def test_research_uses_local_data_and_has_no_metered_search_api(client):
    status = client.get("/api/v1/research/status")
    assert status.status_code == 200
    assert status.json()["campaign_outcome_count"] == 0
    assert status.json()["verdict_status"] == "not_calibrated"
    assert "searches_today" not in status.json()
    assert client.post("/api/v1/research/web/search", json={"query": "gaming clips", "platform": "tiktok"}).status_code == 405


def test_campaign_outcomes_import_idempotently_and_summarize_by_project_and_platform(client, seeded):
    project_id, _ = seeded
    candidate = client.get(f"/api/v1/projects/{project_id}/candidates").json()[0]
    clip = client.post(f"/api/v1/candidates/{candidate['id']}/clip").json()
    revision_id = clip["current_revision"]["id"]
    csv_text = ("post_id,post_url,title,published_at,clip_revision_id,format,total_views_7d,us_views_7d,us_avg_view_duration_seconds,us_avg_view_percentage,shares,saves,comments\n"
                f"p1,https://www.tiktok.com/@me/video/p1,First clip,2026-11-01,{revision_id},story,1200,600,18,72,30,20,8\n"
                "p2,https://www.tiktok.com/@me/video/p2,Second clip,2026-11-02,,story,800,,15,65,10,5,2\n")
    first = client.post("/api/v1/research/outcomes/import", json={"project_id": project_id, "platform": "tiktok", "csv_text": csv_text})
    assert first.status_code == 200 and first.json() == {"imported": 2, "total": 2}
    again = client.post("/api/v1/research/outcomes/import", json={"project_id": project_id, "platform": "tiktok", "csv_text": csv_text.replace(",1200,600,", ",1600,700,")})
    assert again.status_code == 200 and again.json() == {"imported": 2, "total": 2}
    summary = client.get("/api/v1/research/outcomes/summary").json()
    assert summary["count"] == 2
    assert summary["campaigns"] == [{"project_id": project_id, "campaign": "Test", "platform": "tiktok", "count": 2,
        "us_sample_count": 1, "median_total_views_7d": 1200, "median_us_views_7d": 700, "linked_revisions": 1}]
    assert client.get("/api/v1/research/status").json()["verdict_status"] == "not_calibrated"


def test_campaign_outcome_import_rejects_bad_rows_atomically(client, seeded):
    project_id, _ = seeded
    csv_text = ("post_id,title,published_at,total_views_7d,us_views_7d\n"
                "valid,Valid,2026-11-01,100,80\n"
                "bad,Bad,not-a-date,10,20\n")
    response = client.post("/api/v1/research/outcomes/import", json={"project_id": project_id, "platform": "instagram_reels", "csv_text": csv_text})
    assert response.status_code == 422
    assert client.get("/api/v1/research/outcomes/summary").json()["count"] == 0


def test_campaign_outcome_rejects_revision_from_another_project(client, seeded):
    project_id, _ = seeded
    invalid = ("post_id,title,published_at,clip_revision_id,total_views_7d\n"
               "post1,Clip,2026-11-01,does-not-exist,100\n")
    response = client.post("/api/v1/research/outcomes/import", json={"project_id": project_id, "platform": "facebook_reels", "csv_text": invalid})
    assert response.status_code == 422
    assert client.get("/api/v1/research/outcomes/summary").json()["count"] == 0
