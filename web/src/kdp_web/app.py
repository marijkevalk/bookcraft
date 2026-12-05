"""The pages (PRD F12): log in, choose KDP romans or KDP susanne, upload a
manuscript, get the analysis report and the formatted book, download the files.
Where the tool was unsure it picks the best kind itself (top of the report);
the book page lets you correct a pick and offers the full delivery flow."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from jinja2 import Environment, PackageLoader, select_autoescape

from kdp_web import __version__
from kdp_web.auth import Auth
from kdp_web.config import Config
from kdp_web.jobs import Jobs, Step
from kdp_web.uploads import book_name, check_docx, check_image

COOKIE = "kdp_session"
FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.(docx|pdf|html|yml|txt|json)$")
KINDS = ("chapter", "part", "subchapter", "subheading", "text")
PROFILES = ("susanne_pe_profile", "default_profile")
STEPS = {
    "analyze": "Analysis",
    "preview": "Delivery 1 — structure preview and sample pages",
    "format": "The formatted book — e-book, paperback and hardcover",
    "print-pdf": "Print PDFs",
}
REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'"


def create_app(cfg: Config | None = None, start_worker: bool = True) -> FastAPI:
    cfg = cfg or Config.from_env()
    auth = Auth(cfg.state)
    jobs = Jobs(cfg.state / "jobs", cfg.jobs_lock, start=start_worker)
    env = Environment(loader=PackageLoader("kdp_web"), autoescape=select_autoescape())
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg, app.state.auth, app.state.jobs = cfg, auth, jobs

    # --- helpers ---------------------------------------------------------------
    def token(request: Request) -> str | None:
        t = request.cookies.get(COOKIE)
        return t if auth.valid(t) else None

    def page(request: Request, template: str, **ctx: Any) -> HTMLResponse:
        t = token(request) or ""
        html = env.get_template(template).render(
            csrf=auth.csrf(t) if t else "", version=__version__, **ctx
        )
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    def back(url: str, msg: str = "") -> RedirectResponse:
        sep = "&" if "?" in url else "?"
        target = url + (f"{sep}msg={msg}" if msg else "")
        return RedirectResponse(target, status_code=303)

    def guard(request: Request, csrf: str | None = None, post: bool = False) -> Response | None:
        t = token(request)
        if not t:
            return RedirectResponse("/login", status_code=303)
        if post and not auth.csrf_ok(t, csrf):
            return HTMLResponse("This form has expired — go back and try again.", status_code=403)
        return None

    def client_ip(request: Request) -> str:
        host = request.client.host if request.client else "?"
        forwarded = request.headers.get("x-real-ip")
        return forwarded if host in ("127.0.0.1", "::1") and forwarded else host

    def susanne(*args: str) -> Step:
        return Step(
            ["uv", "run", "--no-progress", "--no-sync", "book-susanne", *args],
            str(cfg.current / "book_susanne"),
            {"BOOK_SUSANNE_BOOKS": str(cfg.books)},
        )

    def romans(*args: str, ok: tuple[int, ...] = (0,)) -> Step:
        return Step(
            ["uv", "run", "--no-progress", "--no-sync", "book-formatter", *args],
            str(cfg.current / "romans"),
            ok_codes=ok,
        )

    def run_now(step: Step) -> tuple[bool, str]:
        """Quick commands (an answer, an approval) run while the user waits."""
        try:
            res = subprocess.run(
                step.argv,
                cwd=step.cwd,
                env={**os.environ, **step.env},
                capture_output=True,
                text=True,
                timeout=600,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        return res.returncode == 0, (res.stdout + res.stderr).strip()

    def book_dir(name: str) -> Path | None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", name):
            return None
        d = cfg.books / name
        return d if (d / "settings.yml").exists() else None

    async def read(upload: UploadFile) -> bytes:
        return await upload.read(cfg.max_upload_mb * 1024 * 1024 + 1)

    # --- login ----------------------------------------------------------------
    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, msg: str = "") -> HTMLResponse:
        return page(request, "login.html", msg=msg, configured=auth.configured())

    @app.post("/login")
    def login(request: Request, password: str = Form(...)) -> Response:
        ip = client_ip(request)
        if auth.blocked(ip):
            return back("/login", "Too many attempts — wait 15 minutes.")
        t = auth.login(ip, password)
        if not t:
            return back("/login", "Wrong password.")
        res = RedirectResponse("/", status_code=303)
        res.set_cookie(
            COOKIE, t, httponly=True, secure=cfg.secure_cookies, samesite="strict", max_age=43200
        )
        return res

    @app.post("/logout")
    def logout() -> Response:
        res = RedirectResponse("/login", status_code=303)
        res.delete_cookie(COOKIE)
        return res

    # --- start ----------------------------------------------------------------
    @app.get("/")
    def home(request: Request) -> Response:
        if (r := guard(request)) is not None:
            return r
        # one option only (2026-12-01, Marijke): straight to KDP susanne;
        # /romans stays reachable by its URL
        return RedirectResponse("/susanne", status_code=303)

    # --- KDP susanne ------------------------------------------------------------
    def book_card(d: Path) -> dict[str, Any]:
        """The list page's card: the input file and the two outputs."""
        versions = (
            json.loads((d / "original" / "versions.json").read_text())
            if (d / "original" / "versions.json").exists()
            else []
        )
        report = preview = ebook = inventory = paperback = None
        failed = False
        for r in sorted((d / "rounds").glob("round-*")) if (d / "rounds").exists() else []:
            failed = (r / "FAILED.txt").exists()
            if failed:
                continue
            if (r / "analysis.json").exists() and (r / "report.html").exists():
                report = f"{r.name}/report.html"
                if (r / "Element_Inventory.html").exists():
                    inventory = f"{r.name}/Element_Inventory.html"
            info = json.loads((r / "round.json").read_text()) if (r / "round.json").exists() else {}
            if (r / "NOT_READY.txt").exists():
                continue
            if info.get("delivery") == 1 and (r / "Structure_Preview.docx").exists():
                preview = f"{r.name}/Structure_Preview.docx"
            elif info.get("delivery") == 2 and (r / "Ebook_Formatted.docx").exists():
                ebook = f"{r.name}/Ebook_Formatted.docx"
                if (r / "Paperback_Formatted.docx").exists():
                    paperback = f"{r.name}/Paperback_Formatted.docx"
        return {
            "name": d.name,
            "input": versions[-1]["file"] if versions else None,
            "report": report,
            "inventory": inventory,
            "formatted": ebook or preview,
            "paperback": paperback,
            "failed": failed,
            "busy": report is None and preview is None and ebook is None and not failed,
        }

    def _cards() -> list[dict[str, Any]]:
        if not cfg.books.exists():
            return []
        return [book_card(p) for p in sorted(cfg.books.iterdir()) if (p / "settings.yml").exists()]

    @app.get("/susanne", response_class=HTMLResponse)
    def susanne_start(request: Request, msg: str = "") -> Response:
        if (r := guard(request)) is not None:
            return r
        try:
            last = json.loads(request.cookies.get("kdp_last", "") or "{}")
        except ValueError:
            last = {}
        if not isinstance(last, dict):
            last = {}
        # suggest a free name, so a test run is: pick the file, click upload
        slug = book_name(str(last.get("name", "")))
        if slug and (cfg.books / slug).exists():
            i = 2
            while (cfg.books / f"{slug}-{i}").exists():
                i += 1
            last["name"] = f"{slug}-{i}"
        return page(
            request,
            "susanne_new.html",
            names=[b["name"] for b in _cards()],
            last=last,
            msg=msg,
        )

    @app.get("/susanne/books", response_class=HTMLResponse)
    def susanne_books(request: Request, msg: str = "") -> Response:
        if (r := guard(request)) is not None:
            return r
        return page(request, "susanne_books.html", books=_cards(), msg=msg)

    @app.post("/susanne/new")
    async def susanne_new(
        request: Request,
        name: str = Form(...),
        manuscript: UploadFile | None = None,
        csrf: str = Form(""),
        profile: str = Form(PROFILES[0]),
        answers_from: str = Form(""),
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        slug = book_name(name)
        if not slug:
            return back("/susanne", "Give the book a name (letters and digits).")
        if (cfg.books / slug).exists():
            return back("/susanne", f"A book called {slug} already exists.")
        if manuscript is None:
            return back("/susanne", "Choose the manuscript file.")
        data = await read(manuscript)
        if why := check_docx(manuscript.filename or "", data, cfg.max_upload_mb):
            return back("/susanne", why)
        inbox = cfg.state / "uploads" / secrets.token_hex(6)
        inbox.mkdir(parents=True)
        src = inbox / (book_name(Path(manuscript.filename or "manuscript").stem) or "manuscript")
        src = src.with_suffix(".docx")
        src.write_bytes(data)
        if profile not in PROFILES:
            return back("/susanne", "Choose a known profile.")
        steps = [susanne("init", str(src), "--name", slug, "--profile", profile)]
        if answers_from:
            if book_dir(answers_from) is None:
                return back("/susanne", "No such book to take corrections from.")
            steps.append(susanne("adopt", "--name", slug, answers_from))
        steps.append(susanne("analyze", "--name", slug))
        job = jobs.submit("Analyzing the manuscript", f"/susanne/{slug}/review", steps)
        res = RedirectResponse(f"/jobs/{job}", status_code=303)
        res.set_cookie(
            "kdp_last",
            json.dumps({"name": name, "profile": profile, "answers_from": answers_from}),
            httponly=True,
            secure=cfg.secure_cookies,
            samesite="strict",
            max_age=86400 * 180,
        )
        return res

    def book_state(d: Path) -> dict[str, Any]:
        settings = yaml.safe_load((d / "settings.yml").read_text()) or {}
        rounds = []
        latest_analysis = None
        for r in sorted((d / "rounds").glob("round-*")) if (d / "rounds").exists() else []:
            info = json.loads((r / "round.json").read_text()) if (r / "round.json").exists() else {}
            if (r / "analysis.json").exists():
                latest_analysis = r
            kind = {1: "Delivery 1", 2: "Delivery 2", 3: "Print PDFs"}.get(
                info.get("delivery", 0), "Analysis" if (r / "analysis.json").exists() else "Round"
            )
            files = sorted(
                p.name
                for p in r.iterdir()
                if p.is_file()
                and FILE.match(p.name)
                and p.name not in ("round.json", "checks.json", "analysis.json")
            )
            rounds.append(
                {
                    "name": r.name,
                    "kind": kind,
                    "delivery": info.get("delivery"),
                    "failed": (r / "FAILED.txt").exists(),
                    "not_ready": (r / "NOT_READY.txt").exists(),
                    "files": files,
                    "report": "report.html" if (r / "report.html").exists() else None,
                }
            )
        answered = set(((settings.get("answers") or {}).get("headings") or {}).keys())
        questions = []
        if latest_analysis is not None:
            a = json.loads((latest_analysis / "analysis.json").read_text())
            questions = [q for q in a["structure"]["uncertain"] if q["key"] not in answered]
            images = a.get("images", [])
        else:
            images = []
        approvals = settings.get("approvals") or []
        approved = {x["delivery"] for x in approvals}
        delivered = {r["delivery"] for r in rounds if r["delivery"] and not r["not_ready"]}
        if latest_analysis is None:
            nxt = "analyze"
        elif 1 not in delivered:
            nxt = "preview"
        elif 1 not in approved:
            nxt = "approve1"
        elif 2 not in delivered:
            nxt = "format"
        elif 2 not in approved:
            nxt = "approve2"
        else:
            nxt = "print-pdf"
        last = {
            d: max((str(r["name"]) for r in rounds if r["delivery"] == d), default="")
            for d in (1, 2)
        }
        return {
            "rounds": list(reversed(rounds)),
            "questions": questions,
            "approvals": approvals,
            "next": nxt,
            "last": last,
            "body": settings.get("body"),
            "images": images,
            "manual": settings.get("manual_changes") or [],
        }

    @app.get("/susanne/{name}", response_class=HTMLResponse)
    def susanne_book(request: Request, name: str, msg: str = "") -> Response:
        if (r := guard(request)) is not None:
            return r
        d = book_dir(name)
        if d is None:
            return back("/susanne", "No such book.")
        return page(
            request,
            "susanne_book.html",
            name=name,
            s=book_state(d),
            kinds=KINDS,
            steps=STEPS,
            msg=msg,
        )

    @app.post("/susanne/{name}/answers")
    async def susanne_answers(request: Request, name: str) -> Response:
        form = await request.form()
        if (r := guard(request, str(form.get("csrf", "")), post=True)) is not None:
            return r
        d = book_dir(name)
        if d is None:
            return back("/susanne", "No such book.")
        done = 0
        for k, v in form.items():
            if k.startswith("q:") and str(v) in KINDS:
                ok, out = run_now(susanne("answer", "--name", name, k[2:], str(v)))
                if not ok:
                    return back(f"/susanne/{name}/review", out[-200:])
                done += 1
        return back(
            f"/susanne/{name}/review",
            f"{done} correction(s) saved — nothing is formatted yet; the book uses them.",
        )

    @app.post("/susanne/{name}/run/{step}")
    def susanne_run(request: Request, name: str, step: str, csrf: str = Form("")) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if book_dir(name) is None or step not in STEPS:
            return back("/susanne", "No such book or step.")
        where = f"/susanne/{name}/done" if step == "format" else f"/susanne/{name}"
        title = {
            "format": "Formatting the manuscript",
            "analyze": "Analyzing the manuscript",
        }.get(step, f"{name}: {STEPS[step]}")
        job = jobs.submit(title, where, [susanne(step, "--name", name)])
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.get("/susanne/{name}/review", response_class=HTMLResponse)
    def susanne_review(request: Request, name: str, msg: str = "") -> Response:
        if (r := guard(request)) is not None:
            return r
        d = book_dir(name)
        if d is None:
            return back("/susanne", "No such book.")
        settings = yaml.safe_load((d / "settings.yml").read_text()) or {}
        latest = None
        for rnd in sorted((d / "rounds").glob("round-*")) if (d / "rounds").exists() else []:
            if (rnd / "analysis.json").exists() and not (rnd / "FAILED.txt").exists():
                latest = rnd
        if latest is None:
            return back("/susanne", "No analysis yet — upload the manuscript first.")
        a = json.loads((latest / "analysis.json").read_text())
        overrides = settings.get("overrides") or {}
        items: list[dict[str, str]] = []
        inv_json = latest / "Element_Inventory.json"
        if inv_json.exists():
            items = json.loads(inv_json.read_text())
        # one row per element type: count + how sure, in reading order
        buckets = {
            "chapter title": ("chapter headings", ("chapter",)),
            "part title": ("chapter headings", ("part",)),
            "subchapter title": ("subchapter headings", ("subchapter",)),
            "subheading": ("subsub headings", ("subheading",)),
            "lead-in": ("lead-ins (tussenkopjes)", ()),
            "body paragraph": ("paragraphs", ("text",)),
            "list": ("lists", ()),
            "list item": ("list items", ()),
            "quote": ("quotes", ()),
            "letter": ("letters", ()),
            "quote / letter line": ("quote and letter lines", ()),
            "quote attribution": ("quote attributions", ()),
            "figure": ("images", ()),
            "caption": ("captions", ()),
            "caption source line": ("caption sources", ()),
            "table": ("tables", ()),
            "title-page line": ("title-page lines", ()),
            "imprint line": ("imprint lines", ()),
            "front title": ("front titles", ()),
            "front text": ("front text lines", ()),
            "contents title": ("contents titles", ()),
            "typed contents line": ("typed contents lines", ()),
        }
        rows: dict[str, dict[str, Any]] = {}
        labels_by_element = {el: label for el, (label, _k) in buckets.items()}
        for it in items:
            label, kinds = buckets.get(it["element"], (it["element"], ()))
            labels_by_element.setdefault(it["element"], label)
            row = rows.setdefault(
                label,
                {"label": label, "kinds": list(kinds), "n": 0, "sure": 0, "almost": 0, "unsure": 0},
            )
            row["n"] += 1
            sure = it.get("sure", "rule")
            if sure in ("rule", "answered"):
                row["sure"] += 1
            elif sure == "convention":
                row["almost"] += 1
            else:
                row["unsure"] += 1
        return page(
            request,
            "susanne_review.html",
            name=name,
            rows=list(rows.values()),
            labels_by_element=labels_by_element,
            items=items,
            headings=a["structure"]["headings"],
            numbered_only=bool((overrides.get("detection") or {}).get("numbered_headings_only")),
            counts=a["counts"],
            pages=a["pages"],
            questions=[
                {"key": h["key"], "text": h["text"], "kind": h["kind"], "reason": h["reason"]}
                for h in a["structure"]["uncertain"]
            ],
            kinds=KINDS,
            round_name=latest.name,
            inventory=(latest / "Element_Inventory.html").exists(),
            inventory_pdf=(latest / "Element_Inventory.pdf").exists(),
            profile=str(settings.get("profile", "default_profile")),
            profiles=PROFILES,
            msg=msg,
        )

    @app.post("/susanne/{name}/profile")
    def susanne_profile(
        request: Request, name: str, profile: str = Form(...), csrf: str = Form("")
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if book_dir(name) is None or profile not in PROFILES:
            return back("/susanne", "No such book or profile.")
        job = jobs.submit(
            "Analyzing the manuscript",
            f"/susanne/{name}/review",
            [
                susanne("profile", "--name", name, profile),
                susanne("analyze", "--name", name),
            ],
        )
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.get("/susanne/{name}/done", response_class=HTMLResponse)
    def susanne_done(request: Request, name: str, msg: str = "") -> Response:
        if (r := guard(request)) is not None:
            return r
        d = book_dir(name)
        if d is None:
            return back("/susanne", "No such book.")
        b = book_card(d)
        summary: dict[str, Any] = {}
        overview: dict[str, Any] = {}
        if b["formatted"]:
            rnd = d / "rounds" / b["formatted"].split("/")[0]
            try:
                overview = json.loads((rnd / "overview.json").read_text())
            except (OSError, ValueError):
                overview = {}
            try:
                info = json.loads((rnd / "round.json").read_text())
                checks = json.loads((rnd / "checks.json").read_text())
            except (OSError, ValueError):
                info, checks = {}, {}
            results = [r for rs in checks.values() for r in rs]
            failed: dict[str, str] = {}
            for r in results:
                if r.get("status") == "failed":
                    failed.setdefault(f"{r.get('id')} {r.get('title')}", r.get("detail", ""))
            summary = {
                "round": rnd.name,
                "gate": info.get("gate"),
                "date": str(info.get("date", ""))[:16].replace("T", " "),
                "passed": sum(1 for r in results if r.get("status") == "passed"),
                "failed": [{"what": k, "detail": v} for k, v in failed.items()],
                "not_run": sum(1 for r in results if r.get("status") == "not run"),
            }
        return page(
            request,
            "susanne_done.html",
            b=b,
            name=name,
            summary=summary,
            overview=overview,
            msg=msg,
        )

    @app.post("/susanne/{name}/detection")
    def susanne_detection(
        request: Request, name: str, numbered: str = Form("off"), csrf: str = Form("")
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if book_dir(name) is None:
            return back("/susanne", "No such book.")
        value = "true" if numbered == "on" else "false"
        job = jobs.submit(
            "Analyzing the manuscript",
            f"/susanne/{name}/review",
            [
                susanne("set", "--name", name, "detection.numbered_headings_only", value),
                susanne("analyze", "--name", name),
            ],
        )
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.post("/susanne/{name}/version")
    async def susanne_version(
        request: Request,
        name: str,
        manuscript: UploadFile | None = None,
        csrf: str = Form(""),
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        d = book_dir(name)
        if d is None:
            return back("/susanne", "No such book.")
        if manuscript is None:
            return back(f"/susanne/{name}/review", "Choose the manuscript file.")
        data = await read(manuscript)
        if why := check_docx(manuscript.filename or "", data, cfg.max_upload_mb):
            return back(f"/susanne/{name}/review", why)
        inbox = cfg.state / "uploads" / secrets.token_hex(6)
        inbox.mkdir(parents=True)
        src = inbox / (book_name(Path(manuscript.filename or "manuscript").stem) or "manuscript")
        src = src.with_suffix(".docx")
        src.write_bytes(data)
        job = jobs.submit(
            "Analyzing the manuscript",
            f"/susanne/{name}/review",
            [
                susanne("add-version", str(src), "--name", name),
                susanne("analyze", "--name", name),
            ],
        )
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.post("/susanne/{name}/approve")
    def susanne_approve(
        request: Request,
        name: str,
        round_name: str = Form(...),
        by: str = Form(...),
        body: str = Form(""),
        csrf: str = Form(""),
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if book_dir(name) is None or not re.fullmatch(r"round-\d{3}", round_name):
            return back("/susanne", "No such book or round.")
        who = re.sub(r"[^\w .'-]", "", by)[:60].strip()
        if not who:
            return back(f"/susanne/{name}", "Say who approved it.")
        args = ["approve", "--name", name, round_name, "--by", who]
        if body:
            if not re.fullmatch(r"[A-Ca-c]", body):
                return back(f"/susanne/{name}", "Choose sample page A, B or C.")
            args += ["--body", body]
        _ok, out = run_now(susanne(*args))
        return back(f"/susanne/{name}", out[-200:])

    @app.post("/susanne/{name}/swap-image")
    async def susanne_swap(
        request: Request,
        name: str,
        which: str = Form(...),
        image: UploadFile | None = None,
        csrf: str = Form(""),
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if book_dir(name) is None or image is None or not re.fullmatch(r"#?\d+(\.\d+)*", which):
            return back(f"/susanne/{name}", "Give the image number (#5) or caption number (3.1).")
        data = await read(image)
        if why := check_image(image.filename or "", data, cfg.max_upload_mb):
            return back(f"/susanne/{name}", why)
        inbox = cfg.state / "uploads" / secrets.token_hex(6)
        inbox.mkdir(parents=True)
        suffix = Path(image.filename or "x.png").suffix.lower()
        src = inbox / f"image{suffix}"
        src.write_bytes(data)
        _ok, out = run_now(susanne("swap-image", "--name", name, which, str(src)))
        return back(f"/susanne/{name}", out[-240:])

    @app.post("/susanne/{name}/upload")
    async def susanne_upload(
        request: Request,
        name: str,
        edited: UploadFile | None = None,
        csrf: str = Form(""),
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if book_dir(name) is None or edited is None:
            return back(f"/susanne/{name}", "Choose the edited file.")
        data = await read(edited)
        if why := check_docx(edited.filename or "", data, cfg.max_upload_mb):
            return back(f"/susanne/{name}", why)
        inbox = cfg.state / "uploads" / secrets.token_hex(6)
        inbox.mkdir(parents=True)
        src = inbox / (book_name(Path(edited.filename or "edited").stem) or "edited")
        src = src.with_suffix(".docx")
        src.write_bytes(data)
        job = jobs.submit(
            f"{name}: hand edits", f"/susanne/{name}", [susanne("upload", "--name", name, str(src))]
        )
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.get("/susanne/{name}/rounds/{round_name}/{filename}")
    def susanne_file(request: Request, name: str, round_name: str, filename: str) -> Response:
        if (r := guard(request)) is not None:
            return r
        d = book_dir(name)
        if d is None or not re.fullmatch(r"round-\d{3}", round_name) or not FILE.match(filename):
            return HTMLResponse("Not found", status_code=404)
        p = d / "rounds" / round_name / filename
        # a downloaded book file carries the round's date and time in its name,
        # so downloads from different rounds stay apart (2026-11-30, Marijke)
        download = None
        if filename.endswith(".docx"):
            rj = p.parent / "round.json"
            try:
                when = json.loads(rj.read_text()).get("date", "")[:16]
            except (OSError, ValueError):
                when = ""
            if when:
                stamp = when.replace("T", "_").replace(":", "-")
                download = f"{filename[: -len('.docx')]}_{stamp}.docx"
        return _serve(p, d, download)

    @app.get("/susanne/{name}/original/{filename}")
    def susanne_original(request: Request, name: str, filename: str) -> Response:
        if (r := guard(request)) is not None:
            return r
        d = book_dir(name)
        ok = re.fullmatch(r"v\d{3}-[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.docx", filename)
        if d is None or not ok:
            return HTMLResponse("Not found", status_code=404)
        return _serve(d / "original" / filename, d)

    # --- KDP romans ---------------------------------------------------------------
    @app.get("/romans", response_class=HTMLResponse)
    def romans_page(request: Request, msg: str = "") -> Response:
        if (r := guard(request)) is not None:
            return r
        runs = []
        if cfg.romans_runs.exists():
            for d in sorted(cfg.romans_runs.iterdir(), reverse=True):
                meta = d / "run.json"
                if meta.exists():
                    info = json.loads(meta.read_text())
                    info["files"] = sorted(
                        p.name
                        for p in d.iterdir()
                        if p.is_file()
                        and FILE.match(p.name)
                        and p.name not in ("run.json",)
                        and not p.name.startswith("source")
                    )
                    runs.append(info)
        return page(request, "romans.html", runs=runs, msg=msg)

    @app.post("/romans/new")
    async def romans_new(
        request: Request,
        title: str = Form(...),
        subtitle: str = Form(""),
        series: str = Form(""),
        pen_name: str = Form(...),
        book_number: str = Form("1"),
        manuscript: UploadFile | None = None,
        csrf: str = Form(""),
    ) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        if manuscript is None:
            return back("/romans", "Choose the manuscript file.")
        data = await read(manuscript)
        if why := check_docx(manuscript.filename or "", data, cfg.max_upload_mb):
            return back("/romans", why)
        fields = {
            "Title": title,
            "Subtitle": subtitle,
            "Series": series,
            "Pen name": pen_name,
            "Book number": book_number,
        }
        if any("\n" in v or "\r" in v or len(v) > 200 for v in fields.values()):
            return back("/romans", "Keep the book details on one line each.")
        run_id = secrets.token_hex(5)
        d = cfg.romans_runs / run_id
        d.mkdir(parents=True)
        base = book_name(Path(manuscript.filename or "book").stem) or "book"
        src = d / f"source-{base}.docx"
        src.write_bytes(data)
        (d / "metadata.txt").write_text("".join(f"{k}: {v.strip()}\n" for k, v in fields.items()))
        (d / "run.json").write_text(json.dumps({"id": run_id, "title": title, "file": base}))
        out = d / f"{base}_formatted.docx"
        job = jobs.submit(
            f"KDP romans: {title}",
            "/romans",
            [
                romans(
                    "format",
                    "--template",
                    str(cfg.romans_template),
                    "--source",
                    str(src),
                    "--metadata",
                    str(d / "metadata.txt"),
                    "--output",
                    str(out),
                ),
                romans(
                    "verify",
                    "--source",
                    str(src),
                    "--output",
                    str(out),
                    "--report",
                    str(d / f"{base}_verification.txt"),
                    ok=(0, 1, 2),
                ),
            ],
        )
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.post("/romans/{run_id}/analyze")
    def romans_analyze(request: Request, run_id: str, csrf: str = Form("")) -> Response:
        if (r := guard(request, csrf, post=True)) is not None:
            return r
        d = cfg.romans_runs / run_id
        if not run_id.isalnum() or not (d / "run.json").exists():
            return back("/romans", "No such run.")
        info = json.loads((d / "run.json").read_text())
        src = next(d.glob("source-*.docx"), None)
        if src is None:
            return back("/romans", "The manuscript of this run is missing.")
        job = jobs.submit(
            f"KDP romans: quality analysis of {info['title']}",
            "/romans",
            [
                romans(
                    "analyze",
                    "--source",
                    str(src),
                    "--output",
                    str(d / f"{info['file']}_analysis.pdf"),
                    "--title",
                    info["title"],
                )
            ],
        )
        return RedirectResponse(f"/jobs/{job}", status_code=303)

    @app.get("/romans/{run_id}/{filename}")
    def romans_file(request: Request, run_id: str, filename: str) -> Response:
        if (r := guard(request)) is not None:
            return r
        d = cfg.romans_runs / run_id
        if not run_id.isalnum() or not FILE.match(filename) or filename.startswith("source"):
            return HTMLResponse("Not found", status_code=404)
        return _serve(d / filename, d)

    # --- jobs -------------------------------------------------------------------------
    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job_page(request: Request, job_id: str) -> Response:
        if (r := guard(request)) is not None:
            return r
        job = jobs.get(job_id)
        if job is None:
            return back("/", "No such step.")
        # a soft progress bar: elapsed against what this kind of step usually takes
        pct = None
        if job["status"] == "running":
            expected = 240.0 if "Formatting" in str(job["title"]) else 90.0
            started = float(job["created"])  # type: ignore[arg-type]
            pct = min(95, int(100 * (time.time() - started) / expected))
        return page(request, "job.html", pct=pct, job=job)

    def _serve(path: Path, root: Path, download_name: str | None = None) -> Response:
        try:
            path = path.resolve(strict=True)
            path.relative_to(root.resolve())
        except (OSError, ValueError):
            return HTMLResponse("Not found", status_code=404)
        if path.suffix == ".html":
            return FileResponse(
                path, media_type="text/html", headers={"Content-Security-Policy": REPORT_CSP}
            )
        if path.suffix == ".pdf":
            return FileResponse(
                path,
                media_type="application/pdf",
                headers={"Content-Disposition": f'inline; filename="{path.name}"'},
            )
        return FileResponse(path, filename=download_name or path.name)

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Response:
        res: Response = await call_next(request)
        res.headers.setdefault("X-Frame-Options", "SAMEORIGIN")  # the review embeds our own PDF
        res.headers.setdefault("X-Content-Type-Options", "nosniff")
        res.headers.setdefault("Referrer-Policy", "no-referrer")
        return res

    return app
