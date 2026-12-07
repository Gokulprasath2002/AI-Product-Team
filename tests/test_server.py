"""The web API: localhost-only, uploads, project data, code browser."""

from fastapi.testclient import TestClient

import server
import tracker

client = TestClient(server.app)


def test_team_comes_from_config():
    names = [m["name"] for m in client.get("/api/team").json()]
    assert "Engineering Manager" in names and "QA Engineer" in names


def test_rejects_non_local_host_header():
    r = client.get("/api/team", headers={"host": "evil.example.com"})
    assert r.status_code == 400


def test_upload_must_be_markdown_or_text():
    r = client.post("/api/run", files={"file": ("brd.pdf", b"%PDF", "application/pdf")})
    assert r.status_code == 400


def test_project_detail_tickets_and_code(proj):
    tid = tracker.create_ticket("Task", "T", "D", "Engineering Manager")
    detail = client.get(f"/api/projects/{proj.name}").json()
    assert detail["project"]["name"] == proj.name
    assert client.get(f"/api/projects/{proj.name}/tickets/{tid}").json()["title"] == "T"
    code = client.get(f"/api/projects/{proj.name}/code").json()
    assert proj.branch in code["branches"]
    files = client.get(f"/api/projects/{proj.name}/code/files", params={"ref": proj.branch}).json()["files"]
    assert "docs/brd.md" in files


def test_bad_names_are_refused():
    assert client.get("/api/projects/..%2Fsecret").status_code == 404
    assert client.get("/api/projects/x/code/commit/zzz").status_code in (400, 404)


def test_download_zip_has_the_project_code(proj):
    import io
    import zipfile

    r = client.get(f"/api/projects/{proj.name}/download")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert f"{proj.name}/docs/brd.md" in names
    assert not any("/.git/" in n for n in names)


def test_tests_never_reach_github():
    """main.py loads .env; the test setup must still keep GitHub off."""
    import gitops
    import main  # noqa: F401  (runs load_dotenv)

    assert not gitops.github_on()
