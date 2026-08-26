"""Browser-cookie isolation tests for persisted job history."""
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.job_owner import JOB_OWNER_COOKIE


def test_job_history_isolated_between_browser_cookies():
    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/batch/design",
            json={"designs": [{"name": "isolated", "sequence": "ACGT" * 100}], "params": {}},
        )
        assert created.status_code == 200, created.text
        job_id = created.json()["job_id"]
        owner_cookie = client.cookies.get(JOB_OWNER_COOKIE)
        assert owner_cookie

        own_history = client.get("/api/v1/jobs")
        assert own_history.status_code == 200
        assert job_id in {job["job_id"] for job in own_history.json()["jobs"]}

        client.cookies.set(JOB_OWNER_COOKIE, "a-different-browser-owner", domain="testserver.local", path="/")
        other_history = client.get("/api/v1/jobs")
        assert other_history.status_code == 200
        assert job_id not in {job["job_id"] for job in other_history.json()["jobs"]}
        assert client.get(f"/api/v1/jobs/{job_id}").status_code == 404
        assert client.post(f"/api/v1/jobs/{job_id}/cancel").json()["cancelled"] is False

        client.cookies.set(JOB_OWNER_COOKIE, owner_cookie, domain="testserver.local", path="/")
        assert client.get(f"/api/v1/jobs/{job_id}").status_code == 200
