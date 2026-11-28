"""The eval video player (``core.js`` renderEvalPlayer / openEvalPlayer, ``pages_story.js``
renderFollowVideos) rendered in headless Chrome: a player only for an ``/evalmedia/`` URL, with
``preload="metadata"``, a left/right switch and the outcome of each repeat. Skipped without Chrome.
"""

import json

import pytest
from test_web_ladder_render import CHROME, _render

PAGE = """<!doctype html><meta charset="utf-8"><body><pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "%(lang)s"); } catch (e) {}</script>
<script type="module">
import { renderEvalPlayer, openEvalPlayer } from "/core.js";
import { renderFollowVideos } from "/pages_story.js";
const out = document.getElementById("out");
try {
  const v = { left: "/evalmedia/M/4/left", right: "/evalmedia/M/4/right" };
  const p = renderEvalPlayer(v);
  document.body.append(p);
  const vid = p.querySelector("video");
  const first = { src: vid.getAttribute("src"), preload: vid.getAttribute("preload"),
                  controls: vid.hasAttribute("controls") };
  p.querySelectorAll("button")[1].click();
  const btns = [...p.querySelectorAll("button")];
  const switched = { src: vid.getAttribute("src"),
                     pressed: btns.map((b) => b.getAttribute("aria-pressed")),
                     labels: btns.map((b) => b.textContent) };
  const bad = renderEvalPlayer({ left: "/etc/passwd", right: "javascript:alert(1)" });
  const follow = renderFollowVideos({ trials: [
    { repeat: 1, success: false, failure: "L-PLACE-POSE", video: v },
    { repeat: 0, success: true, video: v },
    { repeat: 2, success: false, failure: "L-PLACE-POSE" },
  ] });
  const none = renderFollowVideos({ trials: [{ repeat: 0, success: true }] });
  const dlg = openEvalPlayer({ ep: "M/l2-s1000103", level: 2, seed: 1000103, repeat: 0,
                               success: false, failure: "L-PLACE-POSE", video: v });
  const dialog = { open: dlg.open, src: dlg.querySelector("video").getAttribute("src"),
                   head: dlg.querySelector(".eval-dialog-head").textContent };
  dlg.close();
  await new Promise((r) => setTimeout(r, 50));
  out.textContent = JSON.stringify({
    first, switched, dialog,
    dialogGone: document.querySelector("dialog") === null,
    bad: { video: bad.querySelector && bad.querySelector("video") !== null, text: bad.textContent },
    cards: [...follow.querySelectorAll(".eval-video-card")].map((c) => [
      c.querySelector(".mono").textContent, c.querySelector(".chip").textContent,
      c.querySelector("video") ? c.querySelector("video").getAttribute("src") : null,
    ]),
    none: none === null,
    text: document.body.textContent + follow.textContent,
  });
} catch (e) { out.textContent = "ERROR " + e + " " + (e && e.stack); }
</script>"""


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(
    ("lang", "ok", "label", "repeat", "none", "sides"),
    [
        ("vi", "Thành công", "đặt lệch", "Lượt lặp #", "Lượt này chưa có video.", ["Trái", "Phải"]),
        (
            "en",
            "Success",
            "placed off target",
            "Repeat #",
            "No video for this rollout.",
            ["Left", "Right"],
        ),
    ],
)
def test_player_renders_for_an_evalmedia_video(
    lang: str, ok: str, label: str, repeat: str, none: str, sides: list[str]
) -> None:
    got = _render(lang, PAGE % {"lang": lang})
    assert got["first"] == {"src": "/evalmedia/M/4/left", "preload": "metadata", "controls": True}
    assert got["switched"] == {"src": "/evalmedia/M/4/right", "pressed": ["false", "true"],
                               "labels": sides}  # fmt: skip
    assert got["bad"] == {"video": False, "text": none}  # no player for any other URL
    assert got["cards"] == [
        [f"{repeat}0", ok, "/evalmedia/M/4/left"],
        [f"{repeat}1", label, "/evalmedia/M/4/left"],
        [f"{repeat}2", label, None],  # a repeat without a video says so
    ]
    assert got["none"] is True  # no video in any repeat: no section
    d = got["dialog"]
    assert d["open"] is True and d["src"] == "/evalmedia/M/4/left"
    assert "M/l2-s1000103" in d["head"] and "seed 1000103" in d["head"] and label in d["head"]
    assert got["dialogGone"] is True
    assert "null" not in json.dumps(got["cards"][:2]) and "undefined" not in got["text"]


CHAT_PAGE = """<!doctype html><meta charset="utf-8"><body><div id="box"></div>
<pre id="out">pending</pre>
<script>try { localStorage.setItem("fw_lang", "%(lang)s"); } catch (e) {}</script>
<script type="module">
import { renderMarkdownInto } from "/chat.js";
const out = document.getElementById("out");
try {
  const md = [
    "Các lượt hỏng vì đặt lệch: `/evalmedia/M/47/left` và [x](https://evil.example/a.mp4).",
    "Đi tới [trang theo dõi](#/follow?level=2&seed=1000103) hoặc [lạ](javascript:alert(1)).",
    "Sai đường dẫn: `/evalmedia/M/47/top` và [trái](/evalmedia/../secret/left).",
    "",
    "| Lượt | Video |",
    "|---|---|",
    "| L2 · seed 1000103 · #2 | [trái](/evalmedia/M/53/left) · [phải](/evalmedia/M/53/right) |",
  ].join("\\n");
  const box = document.getElementById("box");
  renderMarkdownInto(box, md, false, {});
  const btns = [...box.querySelectorAll("button.md-video-btn")];
  const facts = {
    buttons: btns.map((b) => [b.textContent, b.getAttribute("title")]),
    inTable: box.querySelectorAll("td button.md-video-btn").length,
    links: [...box.querySelectorAll("a")].map((a) => [a.getAttribute("href"), a.textContent]),
    text: box.textContent,
  };
  btns[btns.length - 1].click();  // the table's right camera
  await new Promise((r) => setTimeout(r, 300));
  const dlg = document.querySelector("dialog.eval-dialog");
  facts.dialog = dlg && { open: dlg.open, src: dlg.querySelector("video").getAttribute("src"),
    head: dlg.querySelector(".eval-dialog-head").textContent,
    pressed: [...dlg.querySelectorAll(".mode-btn")].map((b) => b.getAttribute("aria-pressed")) };
  out.textContent = JSON.stringify(facts);
} catch (e) { out.textContent = "ERROR " + e + " " + (e && e.stack); }
</script>"""


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome")
@pytest.mark.parametrize(
    ("lang", "left", "right"), [("vi", "▶ trái", "▶ phải"), ("en", "▶ left", "▶ right")]
)
def test_chat_answer_links_to_eval_videos_and_nothing_else(
    lang: str, left: str, right: str
) -> None:
    got = _render(lang, CHAT_PAGE % {"lang": lang})
    assert got["buttons"] == [
        [left, "/evalmedia/M/47/left"],  # bare in backticks
        [left, "/evalmedia/M/53/left"],  # markdown links in a table cell
        [right, "/evalmedia/M/53/right"],
    ]
    assert got["inTable"] == 2
    # the only link drawn is the #/ route; https: and javascript: links stay text
    assert got["links"] == [["#/follow?level=2&seed=1000103", "trang theo dõi ↗"]]
    assert "[x](https://evil.example/a.mp4)" in got["text"]
    assert "[lạ](javascript:alert(1))" in got["text"]
    assert "/evalmedia/M/47/top" in got["text"]  # not a side: plain code
    assert "[trái](/evalmedia/../secret/left)" in got["text"]
    d = got["dialog"]
    assert d["open"] is True and d["src"] == "/evalmedia/M/53/right"
    assert d["pressed"] == ["false", "true"] and "M #53" in d["head"]
