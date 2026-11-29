"""Render #/qa (``renderQaPage``) in headless Chrome with round ``tray-jig-r1`` selected, from a
``story.json`` and ``tasks.json`` the indexer writes from the packaged seed. The Agent QA/QC
bench card is a result of the QA system, so it must show on the jig round too (it used to sit in
``story.demo``, which only round 1 lists), and no model name may reach the page.

The page's ES modules run unchanged; ``fetch`` of ``/api/*`` is stubbed in the test page.
Skipped when no Chrome is installed.
"""

import functools
import html
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

import pytest
from flywheel.console import budget
from flywheel.console.index import story, tasks
from flywheel.console.paths import ConsolePaths

WEB = Path(budget.__file__).parent / "web"
CHROME = next(
    (c for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None
)

PAGE = """<!doctype html><meta charset="utf-8"><body><pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "%(lang)s"); } catch (e) {}</script>
<script type="module">
const out = document.getElementById("out");
try {
  const fx = await (await fetch("/__fixture.json")).json();
  const realFetch = window.fetch.bind(window);
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (u.startsWith("/api/")) {
      const body = u.startsWith("/api/agent_stats") ? fx.agent_stats : [];
      const headers = { "Content-Type": "application/json" };
      return new Response(JSON.stringify(body), { headers });
    }
    return realFetch(url, opts);
  };
  const { state } = await import("/core.js");
  const { renderQaPage } = await import("/pages_ops.js");
  Object.assign(state, {
    tasksDoc: fx.tasks, taskId: "tray", roundId: "%(round)s", storyRawDoc: fx.story,
    catalogDoc: { rows: [] },
  });
  const node = renderQaPage();
  document.body.appendChild(node);
  for (let i = 0; i < 100 && !node.querySelector(".summary"); i++) {
    await new Promise((r) => setTimeout(r, 50));
  }
  out.textContent = JSON.stringify({
    h2: [...node.querySelectorAll("h2")].map((x) => x.textContent),
    stats: [...node.querySelectorAll(".summary .stat")].map((s) =>
      [...s.children].map((x) => x.textContent)),
    boxes: [...node.querySelectorAll(".meta-box")].map((b) =>
      [...b.children].map((x) => x.textContent)),
    text: node.textContent,
  });
} catch (e) { out.textContent = "ERROR " + e; }
</script>"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    page = ""
    fixture = b""

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        if self.path.startswith("/__qa.html") or self.path.startswith("/__fixture.json"):
            is_page = self.path.startswith("/__qa.html")
            body = self.page.encode() if is_page else self.fixture
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if is_page else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *args: object) -> None:
        pass


def _fixture(fw: ConsolePaths, tmp: Path) -> dict[str, Any]:
    tasks.build(fw, tmp)
    story.build(fw, tmp)  # empty FW_ROOT and the packaged seed (cited QA bench)
    doc = json.loads((tmp / "story.json").read_text(encoding="utf-8"))
    # two recorded cases of the jig round; their ids name a model, the page must not show them
    doc["jig"] = {
        "agentqa": [
            {"case_id": "jig-m-100k-modelx", "run_id": "run_a", "clusters": []},
            {"case_id": "jig-m-100k-inv1", "run_id": "run_b", "clusters": []},
        ]
    }
    return {
        "tasks": json.loads((tmp / "tasks.json").read_text(encoding="utf-8")),
        "story": doc,
        "agent_stats": {
            "runs": [],
            "runs_total": 0,
            "findings_total": 0,
            "nemotron_runs": 0,
            "findings": 0,
        },  # fmt: skip
    }


def _render(fx: dict[str, Any], lang: str, rnd: str) -> dict[str, Any]:
    handler = type(
        "H", (_Handler,),
        {"page": PAGE % {"lang": lang, "round": rnd}, "fixture": json.dumps(fx).encode()},
    )  # fmt: skip
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(handler, directory=str(WEB))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as profile:
            argv = [str(CHROME), "--headless=new", "--disable-gpu", "--no-sandbox",
                    f"--user-data-dir={profile}", "--virtual-time-budget=10000", "--dump-dom",
                    f"http://127.0.0.1:{server.server_address[1]}/__qa.html"]  # fmt: skip
            dom = subprocess.run(argv, capture_output=True, text=True, timeout=90).stdout
    finally:
        server.shutdown()
    text = html.unescape(dom.split('<pre id="out">', 1)[1].split("</pre>", 1)[0])
    assert not text.startswith(("ERROR", "pending")), text
    out: dict[str, Any] = json.loads(text)
    return out


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(
    ("lang", "bench", "cases"),
    [
        ("vi", "Bằng chứng benchmark QA", "Ca Agent QA/QC đã ghi của vòng: 2"),
        ("en", "QA benchmark evidence", "Agent QA/QC cases recorded for the round: 2"),
    ],
)
def test_bench_card_and_recorded_cases_on_the_jig_round(
    fw: ConsolePaths, tmp_path: Path, lang: str, bench: str, cases: str
) -> None:
    got = _render(_fixture(fw, tmp_path), lang, "tray-jig-r1")
    assert any(h.startswith(bench) for h in got["h2"]), got["h2"]
    # docs/g0/defect-bench.md §6: 30 / 30 planted defects caught, 0 false alarms on 40 clean jobs
    code = got["boxes"][0]
    assert code[1] == "30 / 30" and "0 / 40" in code[2], code
    tile = next(s for s in got["stats"] if "Agent QA/QC" in s[0])
    assert tile[1] == "0" and tile[-1] == cases, tile
    for word in ("Nemotron", "nemotron", "modelx", "jig-m-100k"):
        assert word not in got["text"], word


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
def test_bench_card_on_round_one_without_a_cases_line(fw: ConsolePaths, tmp_path: Path) -> None:
    got = _render(_fixture(fw, tmp_path), "vi", "tray-r1")
    assert any(h.startswith("Bằng chứng benchmark QA") for h in got["h2"]), got["h2"]
    tile = next(s for s in got["stats"] if "Agent QA/QC" in s[0])
    assert len(tile) == 3 and tile[2] == "Phát hiện: 0", tile  # round 1 lists no story.jig
