"""Render the 60-rollout ladder of the eval page in headless Chrome from a copy of the real index
block (``story.jig.compare60``, PR #266) and fail when a cell reads "not available".

The page's ES modules run unchanged: a local HTTP server serves ``web/`` plus a test page that
imports ``pages_story.js``. Skipped when no Chrome is installed.
"""
# ruff: noqa: E501  (expected cells stay on one line each)

import functools
import html
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest
from flywheel.console import budget

WEB = Path(budget.__file__).parent / "web"
FIXTURE = Path(__file__).parent / "web_fixtures" / "compare60_ladder.json"
CHROME = next(
    (c for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None
)

PAGE = """<!doctype html><meta charset="utf-8"><body><pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "%(lang)s"); } catch (e) {}</script>
<script type="module">
import { compare60Ladder, renderCompare60Ladder } from "/pages_story.js";
const out = document.getElementById("out");
try {
  const c60 = await (await fetch("/__fixture.json")).json();
  const node = renderCompare60Ladder(compare60Ladder({ jig: { compare60: c60 } }));
  out.textContent = JSON.stringify({
    heads: [...node.querySelectorAll("thead th .ladder-run")].map((x) => x.textContent),
    rows: [...node.querySelectorAll("tbody tr")]
      .map((tr) => [...tr.children].map((x) => x.textContent)),
    notes: [...node.querySelectorAll(".ladder-notes li")].map((x) => x.textContent),
  });
} catch (e) { out.textContent = "ERROR " + e; }
</script>"""


MODULES_PAGE = """<!doctype html><meta charset="utf-8"><body><pre id="out">pending</pre>
<script type="module">
const out = document.getElementById("out");
const names = %(names)s;
const bad = [];
for (const name of names) {
  try { await import("/" + name); } catch (e) { bad.push(name + ": " + e); }
}
out.textContent = JSON.stringify({ bad });
</script>"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    lang = "vi"
    page = PAGE
    fixture: bytes | None = None  # the story block served; FIXTURE when None

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        if self.path.startswith("/__ladder.html") or self.path.startswith("/__fixture.json"):
            html = self.path.startswith("/__ladder.html")
            body = self.page.encode() if html else (self.fixture or FIXTURE.read_bytes())
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if html else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *args: object) -> None:
        pass


def _render(lang: str, page: str | None = None, fixture: dict | None = None) -> dict:
    page = page if page is not None else PAGE % {"lang": lang}
    body = json.dumps(fixture).encode() if fixture is not None else None
    handler = type("H", (_Handler,), {"lang": lang, "page": page, "fixture": body})
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(handler, directory=str(WEB))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as profile:
            argv = [str(CHROME), "--headless=new", "--disable-gpu", "--no-sandbox",
                    f"--user-data-dir={profile}", "--virtual-time-budget=10000", "--dump-dom",
                    f"http://127.0.0.1:{server.server_address[1]}/__ladder.html"]  # fmt: skip
            dom = subprocess.run(argv, capture_output=True, text=True, timeout=90).stdout
    finally:
        server.shutdown()
    text = dom.split('<pre id="out">', 1)[1].split("</pre>", 1)[0]
    text = html.unescape(text)
    assert not text.startswith(("ERROR", "pending")), text
    return json.loads(text)


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(
    ("lang", "na", "pct"), [("vi", "Chưa có", "78,3 %"), ("en", "Not available", "78.3%")]
)
def test_ladder_cells_are_filled_from_the_real_block(lang: str, na: str, pct: str) -> None:
    got = _render(lang)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["ladder"]
    assert got["heads"] == [r["run"] for r in fixture["runs"]]
    # success, relaxed at every threshold but the first, reach B, two deviation rows, yaw <= 10
    assert len(got["rows"]) == 1 + (len(fixture["thresholds_cm"]) - 1) + 1 + 2 + 1
    cells = [c for row in got["rows"] for c in row[1:]]
    assert len(cells) == len(got["rows"]) * len(fixture["runs"])
    # B4: "Tới bàn B" is the tray on table B at the end; M has no such count, its cell says so
    reach = next(r for r in got["rows"] if r[0] in ("Tới bàn B", "Reached table B"))
    assert [c.split(" · ")[0] for c in reach[1:-1]] == ["43/60", "50/60", "44/60", "51/60"] and na in reach[-1]
    assert not [c for row in got["rows"] if row is not reach for c in row[1:] if na in c or not c.strip()], got["rows"]
    assert got["rows"][0][-1] == f"47/60 · {pct}"  # M, success at repeat 0
    assert got["rows"][-1][-1].startswith("55/60 · ")  # M, rotation <= 10 of reached B
    assert "42–47/60" in got["notes"][-1]
    assert fixture["reach_b_rule"][lang] in got["notes"]  # the rule the chat lookup gives too


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(("lang", "rest"), [("vi", "lần lặp 0, 1, 2: 54, 56, 51."), ("en", "repeats 0, 1, 2: 54, 56, 51.")])
def test_m_reach_cell_is_its_measurement_with_every_repeat_in_the_note(lang: str, rest: str) -> None:
    """Hiếu, 29/11/2026: with run M's on-table-b.json the cell is repeat 0; the note gives every
    repeat, repeat 0 too, so no reader takes repeat 0 for 60/60."""
    from flywheel.console.index import jig

    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    m = {"path": "fwdata/tray/eval/jig-m-100000-r3/on-table-b.json", "rule": "fixture rule", "geometry": "fixture geometry",
         "script": "s.py", "git_sha": "0" * 40,
         "totals": {"0": {"on_b": 54, "flat": 52, "n": 60}, "1": {"on_b": 56, "flat": 54, "n": 60}, "2": {"on_b": 51, "flat": 49, "n": 60}}}  # fmt: skip
    lad = doc["ladder"]
    lad["reach_b_rule"] = jig.reach_b_rule("M", m)
    next(r for r in lad["runs"] if r["run"] == "M")["reach_b"] = 54
    got = _render(lang, fixture=doc)
    reach = next(r for r in got["rows"] if r[0] in ("Tới bàn B", "Reached table B"))
    assert [c.split(" · ")[0] for c in reach[1:]] == ["43/60", "50/60", "44/60", "51/60", "54/60"]
    note = next(x for x in got["notes"] if x.startswith(("Tới bàn B:", "Reached table B:")))
    assert note == lad["reach_b_rule"][lang] and note.endswith(rest)
    # the file's geometry text is English: shown in the en note only, never inside the vi sentence
    if lang == "vi":
        assert "fixture geometry" not in note and "Hình học" not in note
    else:
        assert "Geometry: fixture geometry." in note


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
def test_every_page_module_loads() -> None:
    """A syntax error or a missing import in any page module breaks its route; load them all."""
    names = sorted(p.name for p in WEB.glob("pages_*.js")) + ["core.js", "chat.js"]
    got = _render("vi", MODULES_PAGE % {"names": json.dumps(names)})
    assert got["bad"] == [], got["bad"]
