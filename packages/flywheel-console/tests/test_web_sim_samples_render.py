"""The Data page's sample cards for a dataset stored as a sim cut (``pages_data.js``
simSamplesForRow / renderSimSampleCards) rendered in headless Chrome: only the selected round's
samples, one playable ``/simmedia/`` video per sample, a link to ``#/sim/<i>`` in that round, and
no other media path. Skipped without Chrome."""

import pytest
from test_web_ladder_render import CHROME, _render

PAGE = """<!doctype html><meta charset="utf-8"><body><pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "%(lang)s"); } catch (e) {}</script>
<script type="module">
import { simSamplesForRow, renderSimSampleCards } from "/pages_data.js";
const out = document.getElementById("out");
try {
  const s = (i) => ({ i, label: "coverage", video: `204ff448/ep_${String(i).padStart(6, "0")}.mp4`,
                      poster: `204ff448/ep_${String(i).padStart(6, "0")}.p03.jpg` });
  const row = { id: "M", sim_samples: [
    { round: "tray-jig-r1", sha8: "204ff448", total: 1037,
      samples: [s(0), s(64), { i: 99, video: "../../etc/passwd.mp4" },
                { i: 98, video: "javascript:x" }] },
  ] };
  const jig = simSamplesForRow(row, "tray-jig-r1", true);
  const node = renderSimSampleCards(jig);
  out.textContent = JSON.stringify({
    otherRound: simSamplesForRow(row, "tray-r1", true),
    noSimAccess: simSamplesForRow(row, "tray-jig-r1", false),
    noLink: simSamplesForRow({ id: "x" }, "tray-jig-r1", true),
    kept: jig.samples.map((x) => x.i),
    line: node.querySelector("p.muted").textContent,
    cards: [...node.querySelectorAll(".sim-sample-card")].map((c) => ({
      ep: c.getAttribute("data-episode"),
      src: c.querySelector("video").getAttribute("src"),
      poster: c.querySelector("video").getAttribute("poster"),
      preload: c.querySelector("video").getAttribute("preload"),
      controls: c.querySelector("video").hasAttribute("controls"),
      href: c.querySelector("a").getAttribute("href"),
    })),
  });
} catch (e) { out.textContent = "ERROR " + e + " " + (e && e.stack); }
</script>"""


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(
    ("lang", "line"),
    [
        ("vi", "2 episode mẫu có video / 1.037 episode của tập cắt."),
        ("en", "2 sample episodes with video / 1,037 episodes in the cut."),
    ],
)
def test_sample_cards_play_the_round_cut_and_link_to_its_sim_page(lang: str, line: str) -> None:
    got = _render(lang, page=PAGE % {"lang": lang})
    assert got["otherRound"] is None and got["noSimAccess"] is None and got["noLink"] is None
    assert got["kept"] == [0, 64]  # a path outside the sim media folder is dropped
    assert got["line"].startswith(line), got["line"]
    assert got["cards"] == [
        {
            "ep": str(i),
            "src": f"/simmedia/204ff448/ep_{i:06d}.mp4",
            "poster": f"/simmedia/204ff448/ep_{i:06d}.p03.jpg",
            "preload": "none",
            "controls": True,
            "href": f"#/sim/{i}?round=tray-jig-r1",
        }
        for i in (0, 64)
    ]
