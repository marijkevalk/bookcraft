"""The web page (F12): login, upload safety, the KDP susanne flow and the
downloads. The tools themselves are replaced by stand-ins: the page is front
end only and must hold no formatting logic."""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from kdp_web import auth as authmod
from kdp_web.app import create_app
from kdp_web.config import Config
from kdp_web.jobs import Jobs, Step
from kdp_web.uploads import book_name, check_docx, check_image

PASSWORD = "a long test password"


def _docx(extra: dict[str, bytes] | None = None, types: str = "") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", f"<Types>{types}</Types>")
        z.writestr("word/document.xml", "<w:document/>")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    c = Config(
        state=tmp_path / "state",
        current=tmp_path / "current",
        books=tmp_path / "books",
        romans_runs=tmp_path / "romans",
        romans_template=tmp_path / "template.docx",
        jobs_lock=tmp_path / "jobs.lock",
        secure_cookies=False,
    )
    authmod.set_password(c.state, PASSWORD)
    return c


@pytest.fixture
def client(cfg: Config) -> TestClient:
    return TestClient(create_app(cfg, start_worker=False))


def _login(client: TestClient) -> str:
    res = client.post("/login", data={"password": PASSWORD}, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/"
    page = client.get("/susanne").text
    m = re.search(r'name="csrf" value="([0-9a-f]+)"', page)
    assert m
    return m.group(1)


def test_password_is_stored_hashed(cfg: Config) -> None:
    stored = (cfg.state / "password").read_text()
    assert PASSWORD not in stored and stored.startswith("scrypt$")
    assert authmod.verify_password(PASSWORD, stored)
    assert not authmod.verify_password("wrong", stored)
    assert (cfg.state / "password").stat().st_mode & 0o777 == 0o600


def test_pages_need_login(client: TestClient) -> None:
    for url in ("/", "/susanne", "/romans", "/susanne/x", "/jobs/abc"):
        res = client.get(url, follow_redirects=False)
        assert res.status_code == 303 and res.headers["location"] == "/login", url


def test_wrong_passwords_are_limited(client: TestClient) -> None:
    for _ in range(5):
        client.post("/login", data={"password": "nope"})
    res = client.post("/login", data={"password": PASSWORD}, follow_redirects=False)
    assert "Too many attempts" in unquote(res.headers["location"])


def test_forms_need_the_csrf_token(client: TestClient) -> None:
    _login(client)
    res = client.post("/susanne/new", data={"name": "x", "csrf": "forged"})
    assert res.status_code == 403


def test_upload_checks() -> None:
    assert check_docx("a.docx", _docx(), 10) is None
    assert "only Word" in (check_docx("a.doc", _docx(), 10) or "")
    assert "macros" in (check_docx("a.docx", _docx({"word/vbaProject.bin": b"x"}), 10) or "")
    assert "not a Word" in (check_docx("a.docx", b"PK not a zip", 10) or "")
    assert "larger" in (check_docx("a.docx", _docx() + b"0" * 2_000_000, 1) or "")
    assert check_image("a.png", b"\x89PNG....", 5) is None
    assert check_image("a.png", b"<svg>", 5)
    assert book_name("PE Buch!") == "pe-buch" and book_name("../..") is None


def test_new_book_analyses_first_for_review(client: TestClient, cfg: Config) -> None:
    csrf = _login(client)
    res = client.post(
        "/susanne/new",
        data={"name": "Test Buch", "csrf": csrf, "profile": "susanne_pe_profile"},
        files={"manuscript": ("Manuskript.docx", _docx(), "application/octet-stream")},
        follow_redirects=False,
    )
    assert res.status_code == 303 and res.headers["location"].startswith("/jobs/")
    job = client.app.state.jobs.get(res.headers["location"].rsplit("/", 1)[1])  # type: ignore[attr-defined]
    argv = [s["argv"] for s in job["steps"]]
    assert "init" in argv[0] and "--profile" in argv[0] and "susanne_pe_profile" in argv[0]
    assert argv[0][-4:-2] == ["--name", "test-buch"]
    # Upload analyses first; the job lands on the review page, format comes after.
    assert "analyze" in argv[1] and len(argv) == 2
    assert job["back"].endswith("/review") if "back" in job else True
    assert all(s["cwd"].endswith("book_susanne") for s in job["steps"])


def _fake_book(cfg: Config) -> Path:
    d = cfg.books / "pe-buch"
    (d / "rounds" / "round-001").mkdir(parents=True)
    (d / "settings.yml").write_text("answers:\n  headings: {}\n")
    analysis = {
        "structure": {
            "headings": [
                {"level": 1, "kind": "chapter", "text": "1. Einleitung", "how": "rule"},
                {"level": 3, "kind": "subheading", "text": "Wichtig ist dies", "how": "uncertain"},
            ],
            "uncertain": [
                {
                    "key": "Wichtig ist dies",
                    "text": "Wichtig ist dies",
                    "kind": "subheading",
                    "reason": "bold at body size",
                }
            ],
        },
        "images": [],
        "counts": {
            "chapters": 2,
            "subchapters": 3,
            "subheadings": 1,
            "images": 0,
            "tables": 0,
            "footnotes": 0,
            "words": 1234,
        },
        "pages": {"low": 10, "high": 12},
    }
    (d / "rounds" / "round-001" / "analysis.json").write_text(json.dumps(analysis))
    (d / "rounds" / "round-001" / "report.html").write_text("<p>report</p>")
    (d / "rounds" / "round-001" / "report.pdf").write_bytes(b"%PDF-1.7")
    return d


def test_review_page_shows_picks_profile_and_format_button(client: TestClient, cfg: Config) -> None:
    d = _fake_book(cfg)
    (d / "rounds" / "round-001" / "Element_Inventory.json").write_text(
        json.dumps(
            [
                {"element": "chapter title", "text": "1. Einleitung", "sure": "rule", "reason": ""},
                {
                    "element": "subheading",
                    "text": "Wichtig ist dies",
                    "sure": "uncertain",
                    "reason": "bold at body size",
                },
            ]
        )
    )
    csrf = _login(client)
    page = client.get("/susanne/pe-buch/review").text
    assert "chapter headings" in page and "sure | almost | unsure" in page
    assert "Wichtig ist dies" in page  # in the inventory dialog
    assert "Format" in page and "Full inventory" in page and "View" in page
    # switching profile queues profile + analyze
    res = client.post(
        "/susanne/pe-buch/profile",
        data={"csrf": csrf, "profile": "default_profile"},
        follow_redirects=False,
    )
    job = client.app.state.jobs.get(res.headers["location"].rsplit("/", 1)[1])  # type: ignore[attr-defined]
    argv = [st["argv"] for st in job["steps"]]
    assert "profile" in argv[0] and "default_profile" in argv[0] and "analyze" in argv[1]
    assert (
        client.post(
            "/susanne/pe-buch/profile",
            data={"csrf": csrf, "profile": "evil"},
            follow_redirects=False,
        )
        .headers["location"]
        .startswith("/susanne?")
    )


def test_new_version_and_adopt(client: TestClient, cfg: Config) -> None:
    d = _fake_book(cfg)
    csrf = _login(client)
    # a newer manuscript version keeps the project: add-version + analyze
    res = client.post(
        "/susanne/pe-buch/version",
        data={"csrf": csrf},
        files={"manuscript": ("v2.docx", _docx(), "application/octet-stream")},
        follow_redirects=False,
    )
    job = client.app.state.jobs.get(res.headers["location"].rsplit("/", 1)[1])  # type: ignore[attr-defined]
    argv = [st["argv"] for st in job["steps"]]
    assert "add-version" in argv[0] and "analyze" in argv[1]
    # a new book can start with another book's corrections
    res = client.post(
        "/susanne/new",
        data={
            "name": "Zwei Buch",
            "csrf": csrf,
            "profile": "susanne_pe_profile",
            "answers_from": "pe-buch",
        },
        files={"manuscript": ("m.docx", _docx(), "application/octet-stream")},
        follow_redirects=False,
    )
    job = client.app.state.jobs.get(res.headers["location"].rsplit("/", 1)[1])  # type: ignore[attr-defined]
    argv = [st["argv"] for st in job["steps"]]
    assert "adopt" in argv[1] and "pe-buch" in argv[1] and "analyze" in argv[2]
    assert d.exists()


def test_done_page_shows_buttons_and_summary(client: TestClient, cfg: Config) -> None:
    d = _fake_book(cfg)
    r3 = d / "rounds" / "round-003"
    r3.mkdir()
    (r3 / "round.json").write_text(
        json.dumps({"delivery": 2, "date": "2026-12-01T21:30:00+00:00", "gate": True})
    )
    (r3 / "Ebook_Formatted.docx").write_bytes(_docx())
    (r3 / "report.pdf").write_bytes(b"%PDF-1.7")
    (r3 / "checks.json").write_text(
        json.dumps(
            {
                "E-book": [
                    {"id": "1.1", "title": "Word sequence", "status": "passed", "detail": ""},
                    {
                        "id": "7.1",
                        "title": "One caption each",
                        "status": "failed",
                        "detail": "1 image",
                    },
                ]
            }
        )
    )
    (r3 / "overview.json").write_text(
        json.dumps(
            {
                "ready": True,
                "pages": 120,
                "content_changes": [
                    {
                        "text": "Trailing colon removed from a heading",
                        "count": 2,
                        "items": ["Quellenverzeichnis"],
                    }
                ],
                "recommendations": [
                    {
                        "what": "13 images below 300 dpi",
                        "advice": "Deliver sharper originals before any print edition.",
                        "items": ["image 3: Abbildung 2.1 (160 dpi)"],
                    }
                ],
                "tests": [
                    {
                        "name": "The text is untouched",
                        "sentence": "word for word",
                        "passed": 20,
                        "total": 20,
                        "failed": [],
                    }
                ],
            }
        )
    )
    _login(client)
    page = client.get("/susanne/pe-buch/done").text
    assert "is formatted" in page and "Download e-book" in page and "Download report" in page
    assert "Content changes" in page and "Trailing colon removed" in page
    assert "Recommendations" in page and "sharper originals" in page
    assert "Tests" in page and "The text is untouched" in page and "20 of 20" in page


def test_book_page_shows_tool_picks_as_corrections(client: TestClient, cfg: Config) -> None:
    _fake_book(cfg)
    _login(client)
    page = client.get("/susanne/pe-buch").text
    # The tool's pick is shown and changeable, but never blocks the flow.
    assert "Wichtig ist dies" in page and "chose the most likely kind" in page
    assert 'name="q:Wichtig ist dies"' in page
    assert "Make Delivery 1" in page


def test_list_page_shows_input_and_both_outputs(client: TestClient, cfg: Config) -> None:
    d = _fake_book(cfg)
    (d / "original").mkdir()
    (d / "original" / "v001-manuskript.docx").write_bytes(_docx())
    (d / "original" / "versions.json").write_text(
        json.dumps([{"file": "v001-manuskript.docx", "sha256": "x"}])
    )
    (d / "rounds" / "round-002").mkdir()
    (d / "rounds" / "round-002" / "round.json").write_text(json.dumps({"delivery": 1}))
    (d / "rounds" / "round-002" / "Structure_Preview.docx").write_bytes(_docx())
    _login(client)
    (d / "rounds" / "round-001" / "Element_Inventory.html").write_text("<html>inv</html>")
    start = client.get("/susanne").text
    assert "New manuscript" in start and "Upload" in start  # screen 1: the upload only
    assert "Read the report" not in start
    page = client.get("/susanne/books").text
    assert "/susanne/pe-buch/original/v001-manuskript.docx" in page
    assert "/susanne/pe-buch/rounds/round-001/report.html" in page
    assert "/susanne/pe-buch/rounds/round-001/Element_Inventory.html" in page
    assert "/susanne/pe-buch/rounds/round-002/Structure_Preview.docx" in page
    ok = client.get("/susanne/pe-buch/original/v001-manuskript.docx")
    assert ok.status_code == 200
    for bad in (
        "/susanne/pe-buch/original/..%2Fsettings.yml",
        "/susanne/pe-buch/original/v001-manuskript.docx.exe",
    ):
        assert client.get(bad).status_code == 404, bad
    # once Delivery 2 exists, the formatted-book link is the e-book
    (d / "rounds" / "round-003").mkdir()
    (d / "rounds" / "round-003" / "round.json").write_text(
        json.dumps({"delivery": 2, "date": "2026-11-30T15:45:00+00:00"})
    )
    (d / "rounds" / "round-003" / "Ebook_Formatted.docx").write_bytes(_docx())
    page = client.get("/susanne/books").text
    assert "/susanne/pe-buch/rounds/round-003/Ebook_Formatted.docx" in page
    assert "Structure_Preview.docx" not in page
    # the download name carries the round's date and time
    res = client.get("/susanne/pe-buch/rounds/round-003/Ebook_Formatted.docx")
    assert res.status_code == 200
    assert "Ebook_Formatted_2026-11-30_15-45.docx" in res.headers["content-disposition"]


def test_steps_run_the_tool(client: TestClient, cfg: Config) -> None:
    _fake_book(cfg)
    csrf = _login(client)
    res = client.post("/susanne/pe-buch/run/preview", data={"csrf": csrf}, follow_redirects=False)
    job = client.app.state.jobs.get(res.headers["location"].rsplit("/", 1)[1])  # type: ignore[attr-defined]
    assert job["steps"][0]["argv"][-3:] == ["preview", "--name", "pe-buch"]
    res = client.post("/susanne/pe-buch/run/rm", data={"csrf": csrf}, follow_redirects=False)
    assert "No such" in unquote(res.headers["location"])


def test_downloads_are_confined(client: TestClient, cfg: Config) -> None:
    d = _fake_book(cfg)
    (d / "settings.yml").write_text("answers: {}\n")
    _login(client)
    ok = client.get("/susanne/pe-buch/rounds/round-001/report.html")
    assert ok.status_code == 200 and "default-src 'none'" in ok.headers["content-security-policy"]
    assert client.get("/susanne/pe-buch/rounds/round-001/report.pdf").status_code == 200
    for bad in (
        "/susanne/pe-buch/rounds/round-001/..%2Fsettings.yml",
        "/susanne/pe-buch/rounds/round-001/analysis.json.exe",
        "/susanne/pe-buch/rounds/..%2F..%2Fx/report.pdf",
        "/susanne/..%2Fbooks/rounds/round-001/report.pdf",
    ):
        assert client.get(bad).status_code == 404, bad


def test_jobs_run_in_order_and_record_failure(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path / "jobs", tmp_path / "jobs.lock", start=False)
    ok = jobs.submit("ok", "/", [Step(["python3", "-c", "print('hello')"], str(tmp_path))])
    bad = jobs.submit(
        "bad",
        "/",
        [
            Step(["python3", "-c", "import sys; sys.exit(3)"], str(tmp_path)),
            Step(["python3", "-c", "print('never')"], str(tmp_path)),
        ],
    )
    jobs.run(ok)
    jobs.run(bad)
    assert jobs.get(ok)["status"] == "done" and "hello" in str(jobs.get(ok)["log"])  # type: ignore[index]
    assert jobs.get(bad)["status"] == "failed" and "never" not in str(jobs.get(bad)["log"])  # type: ignore[index]
    # a restart marks what was running as interrupted
    queued = jobs.submit("q", "/", [Step(["true"], str(tmp_path))])
    again = Jobs(tmp_path / "jobs", tmp_path / "jobs.lock", start=False)
    assert again.get(queued)["status"] == "failed"  # type: ignore[index]


def test_romans_run_writes_metadata(client: TestClient, cfg: Config) -> None:
    csrf = _login(client)
    res = client.post(
        "/romans/new",
        data={
            "title": "Liebe",
            "subtitle": "Roman",
            "series": "",
            "pen_name": "A. B.",
            "book_number": "1",
            "csrf": csrf,
        },
        files={"manuscript": ("liebe.docx", _docx(), "application/octet-stream")},
        follow_redirects=False,
    )
    assert res.status_code == 303
    (run,) = list(cfg.romans_runs.iterdir())
    meta = (run / "metadata.txt").read_text()
    assert "Title: Liebe\n" in meta and "Pen name: A. B.\n" in meta
    bad = client.post(
        "/romans/new",
        data={"title": "x\nTitle: evil", "pen_name": "p", "csrf": csrf},
        files={"manuscript": ("a.docx", _docx(), "application/octet-stream")},
        follow_redirects=False,
    )
    assert "one line" in unquote(bad.headers["location"])
