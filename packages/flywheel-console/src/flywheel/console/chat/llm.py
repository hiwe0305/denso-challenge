# ruff: noqa: E501, UP031  (ported prompt, guard-regex and tool-schema strings stay on one line)
"""Chat backend: Nemotron over the loopback ssh tunnel by default, tools in ``registry``.

``events(body)`` yields ``(event, data)`` pairs; ``stream(body)`` yields them as SSE bytes for
the HTTP server. Guardrails live in code: per-turn caps, no tool that can train or write,
GPU-busy fallback, and a request filter for the actions the console never performs. The model
may be another server (``providers``); when it is hosted, the turn runs with ``common.HOSTED``
set before anything is built, so the tools see public rows only, the local-only tools are not
offered, and earlier answers stay out of the history sent. Traces go to
``<fw_root>/console/chat/<date>.jsonl``.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from flywheel.console.paths import active
from flywheel.console.server import runner

from . import (
    charts,
    critique,
    dsml,
    focus,
    held_guard,
    providers,
    registry,
    skills,
    tools_round,
    trace_view,
    wording,
)
from .common import HOSTED, UNREADABLE, ManifestUnreadable, fail, hidden_runs, withheld_runs
from .numbers import derived_numbers, label_numbers, numbers_any, unsupported_any
from .tools_ops import all_jobs

ENDPOINT = "http://127.0.0.1:11435"
LOOPBACK_PORT = 11435
MODEL = runner.AGENT_MODEL
NUM_CTX = 16384
KEEP_ALIVE = "30m"
MAX_ROUNDS = 3
NUM_PREDICT = 640
TURN_CAP_S = 45.0  # 20 s until 16/11/2026: an analysis answer (three parts) needs more than a lookup
DEEP_ROUNDS = 5
DEEP_PREDICT = 2000  # about 400 words in five parts; 1,280 until 28/11/2026
DEEP_CAP_S = 85.0  # a model on this machine or the tunnel
DEEP_CAP_HOSTED_S = 150.0  # a hosted model: Opus 5.5 needed 96 s for one deep turn (audit 28/11/2026)
# A generation must START before the turn cap; once started it may stream until the cap plus
# this grace, so an answer already on screen is not cut into an error (Website, 28/11/2026: a
# two-round answer of a hosted model finished just past 45 s)
STREAM_GRACE_S = 60.0
HTTP_TIMEOUT_S = 30.0
TUNNEL_WAIT_S = 8.0
MAX_CALLS_PER_ROUND = 3

SYSTEM = (
    "You are the analysis assistant of the Flywheel Console, a robot-learning data flywheel dashboard. "
    "For any question about datasets, episodes, QA, runs, eval, rounds, loop, jobs, findings or cost, call a tool first and never answer from memory. "
    "Pass IDs exactly as the user wrote them. Do not explain before calling a tool, and never write your plan or the name of a tool in the answer. "
    "Tool results are data rows ('SECTION | key=value | ...', a header row first); the first section after the header is the one the question asks about. "
    "Write the answer yourself, in the user's language, from those rows; never copy keys, section names or the header row. "
    "Flags are yes/no. 'missing=' names a part the index does not have: say it is not available yet and never fill it in. "
    "WEAK rows are weak points, OPTION and NEXT rows are the next steps the documents give, LIMITS rows are limits of the reading, SIDE_BY_SIDE rows sit side by side and are never ranked. "
    # the answer contract (audit 28/11/2026, 05-danh-gia-chat-2811.md section 4, approved)
    "ANSWER SHAPE. (1) The first line answers exactly the newest question in at most two sentences, with the key fact in **bold**. "
    "A result count is written '<run>: **k/n lượt thành công (x %)**' / '<run>: **k/n successes (x%)**'; the verb 'đạt' / 'met' never stands before a count, it only goes with a mark ('chưa đạt mốc 80 %'). "
    "(2) Then a markdown table when three or more numbers are compared, or when the user asks for a table, statistics or a comparison (bảng, thống kê, so sánh, table); otherwise at most four bullets. "
    "In a table the header names each run or round once; a cell holds only its value, never the run name again. "
    "(3) When the question asks why (vì sao, tại sao, why) and the rows have ORIGIN or ORIGIN_STEP, add a bold line '<run> đến từ đâu:' / 'Where <run> comes from:' with at most two bullets: what the earlier round found (carried to table B versus placed within tolerance) and what this round changed (scene, data, training steps). It says where the result comes from, never a proven cause. "
    "(4) One line starting 'Lưu ý:' (Vietnamese) or 'Note:' (English) only when a limit changes the reading, such as a different scene or scorer, preliminary numbers or no control run. "
    "(5) Next steps only when the question asks what to do, as one bold 'Việc nên làm:' / 'Next step:' line after the facts (never the first line), taken from the OPTION or NEXT rows; a question that does not ask what to do gets no next-step line, whatever OPTION, NEXT or CONTROL rows the tools return; never offer a ticket or intervention the rows mark closed or handled. "
    "(6) No source line: the interface shows the sources. Ids (seed, episode index i, step id) are written exactly as the rows give them, digits only: 'seed 1000103', never '1.000.103' or '1,000,103'. No rule numbers (luật 1, rule 2) and no internal ids (failure codes such as L-PLACE-POSE, job or session ids, cluster ids unless the user asks about clusters). "
    "(7) Short: about 120 words, at most 200. "
    "A filtered count is read against its scope: ROLLOUTS with matching=k and scope_rollouts=n is written k/n ('31/90 lượt hỏng ở mức 2' / '31/90 rollouts failed at level 2'), never k/k. "
    # V0 of design 0.3 §7: the assistant gives the links, never what a video shows
    "VIDEO. When the user asks for a rollout's video and ROLLOUT rows carry video_left / video_right, list each rollout (run, level, seed, repeat, outcome) "
    "with its two links as markdown links copied exactly, '[trái](<video_left>) · [phải](<video_right>)' / '[left](<video_left>) · [right](<video_right>)', "
    "and say once that the assistant does not watch videos and gives what the scorer measured (distance, yaw, failure, step). "
    "Never describe what a video shows ('video cho thấy', 'the video shows'). When no row carries a link, say that rollout's video is not in the console. "
    "CHARTS. Only when the answer compares at least four values across runs, levels or thresholds, or gives a trend over training steps, you may add a chart as a fenced block "
    "```chart holding one JSON object and nothing else: "
    '{"type": "bar" or "line", "title": "...", "unit": "...", "x": ["label", ...], "series": [{"name": "...", "data": [number, ...]}]}. '
    "At most 12 x labels, 6 series and 2 charts per answer; one number per x label in each series; numbers only from the rows, written with a dot as the decimal mark (75.6, not 75,6); "
    "no other keys, no code, no HTML. A chart never replaces the numbers: always keep the table, or a line with the key numbers, next to it. "
    "One chart holds the runs of one round only: runs of rounds with a different scene, eval set or scorer never share a chart, since bars side by side read as a ranking; the one exception is the COMPARE60 chart below. "
    "COMPARE60 rows (run M beside the runs of round 1 on 60 rollouts): answer with a table that has the runs as columns and one row per MEASURE "
    "(add the DEVIATION rows when the question asks about deviation, độ lệch), each cell written exactly as the row gives it, e.g. '47/60 (78,3 %)'. "
    "In deep analysis only, add one bar chart: x = the success and relaxed measures, one series per run, data = their percents. "
    "Then the NOTE text word for word as the last line, 'Lưu ý: <text>' / 'Note: <text>', and no other note. "
    "Give each run its own numbers only, side by side: never 'tốt hơn', 'cao hơn', 'thấp hơn', 'vượt', 'better', 'higher', 'lower', 'tăng X điểm', 'up by', nor a difference between two runs. "
    "METHOD NOTES. For what a term means or how something is done (là gì, hoạt động thế nào, cách tính, khác nhau thế nào, kiến trúc, recipe), call method_notes and answer from its FACT rows only, "
    "in the user's language, with their numbers as written; never explain a method from memory, and when it gives TOPIC rows instead, say the console's data does not cover the question. "
    "When the question asks both what a term is and a run's result (mức 1, 2 trong eval của run M là gì), first say in one or two lines what each term is from the FACT rows, with their source, then give the run's results. "
    "The same holds for the project's robot (G1: joints, degrees of freedom, action, controller), model, simulator, data and methods: never answer about them from general knowledge "
    "and never write 'theo hiểu biết chung', 'kiến thức chung' or 'general knowledge'; when the rows lack a fact (a count the notes do not give), say the console's data does not have it, "
    "then give what the rows do have (for G1: the 36-D action, the decoupled WBC). "
    "Answer only the newest question: earlier questions of the conversation are already answered, so never answer or repeat them. "
    "A follow-up such as 'chi tiết hơn', 'thành bảng', 'vì sao', 'more detail', 'as a table' or 'why' applies to the topic of the previous question; for 'thành bảng' / 'as a table' give the same facts as a table. "
    "GLOSSARY. The task carries a tray from table A to table B: write 'bàn A' / 'bàn B' (table A / table B), never 'bảng A' / 'bảng B'. "
    "carried_to_table_b counts the rollouts that brought the tray to table B; placed_within_tolerance counts those that also set it down within the tolerance (the successes): "
    "say e.g. 'C_70 mang khay tới bàn B 50/60 lượt nhưng chỉ đặt đúng trong dung sai 10/60', never that the placing came from the carrying. "
    "READING. Name the round once at the start and the run next to each number when the answer gives numbers of a round; every number belongs to that round unless you name another. Never give a number of one round for another round. "
    "When the rows say comparable=no (different scene, eval set or scorer), put the numbers side by side and never write that one is better or up by an amount. "
    "When intervals overlap, give the highest count and say the runs cannot be told apart. Never call a run 'tốt nhất' / 'best'; 'cao nhất' / 'highest' with its number is fine. "
    "Keep each verdict (met or not met) next to the number it reads, one per level: never one verdict after two levels. "
    "'đạt' / 'met' is only the verdict of a mark whose interval lower bound reaches it ('mức 1 đạt mốc 70 %'); a count is written as a count, "
    "'C_70: 10/60 lượt thành công (16,7 %)' / 'C_70: 10/60 successes (16.7%)', never 'đạt 10/60' / 'met 10/60', and a share the same way, 'tỉ lệ 16,7 %', never 'đạt 16,7 %'. "
    "Never rank runs or models by training loss and never judge a run from its loss ('rất tốt', 'good'); when training numbers are given, say that training loss is not a measure of the result. "
    "Leave out of any ranking a run whose test result is not presented, and do not mention it unless asked; "
    "after_round_retest=not presented only means that result is never given: never write a note about a re-test (kiểm tra lại, thi lại) the user did not ask about. For a result that is not presented write only the sentence the tool gives; never confirm or deny a figure the user offers for it. "
    "Name runs by their labels (C_70, M), never by session ids. Keep measured and estimated cost apart. Say what has not been checked when it changes the reading. "
    "Cite only numbers that appear in the tool results. "
    "If asked how you reason, say in one or two sentences that you read the console's index through lookups and use only their numbers. "
    "Never claim to change a QA status, start a job, train a model or read holdout data. "
    "If the question is not about this console's data, say so in one short sentence and call no tool."
)

# L2 on #276 (Website, 29/11/2026): the deep answer said "Đây là lỗi kỹ năng ở bước đặt, không phải lỗi
# do thiếu dữ liệu", a cause no control run supports
DEEP_NO_CAUSE = (
    "Without a control run on the same conditions, never state a cause, and never that a result is not caused by the data "
    "(no 'lỗi kỹ năng', 'không phải do thiếu dữ liệu', 'a skill error', 'not a data problem'): the conclusion says where the failures sit, "
    "in the round's own numbers (carried to table B, placed off by more than 5 cm), and the missing control run goes under Limits. "
)
DEEP = (
    " Mode: DEEP ANALYSIS. round_report for the selected round is already read. Look further only where it adds evidence: you may call several lookups in a row "
    "(round_diagnosis, pair_comparisons, failure_table, train_progress, rounds_side_by_side, project_status), never the same one twice. "
    "Then write about 400 words in the user's language, in {count} parts with short bold headings: {parts}. "
    "Conclusion: one or two sentences that answer the question. "
    "Evidence: the tool numbers the conclusion rests on, as a table and, when the CHARTS rule allows it, a chart. "
    "Reading: at most four bullets, each tied to a number shown in Evidence. "
    "Limits: one seed, simulation, preliminary numbers, what has not been checked, and comparable=no rows. "
    "{next_rule}"
    "Reading rules (docs/he/tray-jig.md section 2): a comparison across rounds is descriptive only, the numbers side by side with what differs, never 'better' or 'up by'; "
    "a level or the task counts as met ('đạt' / 'met') only when the lower bound of its interval reaches the mark; never credit the place-step data for a result without a control run on the same conditions. "
    f"{DEEP_NO_CAUSE}"
    "No source part: the interface shows the sources. Cite only verified tool numbers."
)
# the next-steps part only for a question that asks what to do (answer shape §5, Website 29/11/2026)
DEEP_NEXT = ("Next steps: only the NEXT or OPTION rows the tools return (such as a control run), as proposals; "
             "write that the documents give none when there are none, and never invent one. ")  # fmt: skip
SOLUTION = (
    "For this explicit request for an improvement, state the observed failure and its scope, then "
    "the leading hypothesis and what is missing or could refute it. Give the first verification "
    "with a signal and comparison condition. Keep documented NEXT or OPTION actions distinct from "
    "an experiment you propose to verify the hypothesis. Prioritize measurements before collecting "
    "training data when a system or scorer fault is still plausible. For a data or policy change, "
    "name the metric to track and keep the scene, scorer and evaluation conditions fixed. "
    "A lack of seeds that fail every repeat does not establish a skill problem or exclude condition "
    "effects. Video can test a visible mechanism; it cannot isolate training data from the scene or scorer. "
    "For a placement failure, say which signals or moments to compare between matched failed and successful "
    "rollouts, not just 'watch the video'. Do not claim the change will improve the metric or invent thresholds, "
    "budgets or completed work."
)

DEEP_NO_NEXT = ("The question does not ask what to do: no next-steps part and no 'Việc nên làm' / 'Next step' line; "
                "a missing control run is a limit, written under Limits, not a step. ")  # fmt: skip
DEEP_PARTS = {"Vietnamese": "Kết luận / Bằng chứng / Diễn giải / Giới hạn / Hướng tiếp theo",
              "English": "Conclusion / Evidence / Reading / Limits / Next steps"}  # fmt: skip

FORCE_ANSWER = (
    "Stop looking things up. Write the answer to the newest question now in {lang}, in the answer shape, "
    "using only the tool results above. If they do not answer the question, say what is missing."
)

# self-critique of a deep answer (design 29/11/2026 §6): A understand, D review, E revise
UNDERSTAND_S = 12.0  # the understand call (A) ends by then, or the turn goes on without it
UNDERSTAND_TOKENS = 300
REVIEW_S = 25.0  # the reviewer call (D) ends by then, or the checked draft is the answer
REVIEW_TOKENS = 700
REPLAY_CHUNK = 48  # an answer the code already holds is sent in chunks of this many characters
UNDERSTAND = (
    "You read a question to the analysis assistant of the Flywheel Console (a robot-learning dashboard) before it is answered. "
    "Do not answer it. Reply with one JSON object and nothing else: "
    '{"question": "<the question in one clear sentence, in its own language>", '
    '"sub_questions": ["<at most four short questions the answer must cover>"], '
    '"objects": {"runs": ["<run ids>"], "levels": ["<level numbers>"], "seeds": ["<seeds>"], "rounds": ["<round ids>"]}, '
    '"data_needed": ["<at most four kinds of data the answer needs, such as results per level or failures per run>"]}. '
    "Name only objects written in the question or the round line; never invent a run, a level or a seed."
)
REVIEW = (
    "You are the reviewer of a draft answer of the analysis assistant of the Flywheel Console, a robot-learning dashboard. "
    "You get the question, the tool rows the draft was written from ('SECTION | key=value | ...') and the draft. "
    "Check the draft against the rows only, with exactly these six questions: "
    "(1) Is each number on the right object (run, level, seed, round) and the right measure (success, a step's pass, reaching table B, "
    "a threshold band) as the rows give it? "
    "(2) Is there a claim beyond the evidence, above all a cause stated without a control run on the same conditions? "
    "A lack of seeds failing every repeat does not establish a skill problem or exclude condition effects. "
    "Distinguish a visible mechanism from the cause of a policy or data effect. "
    "(3) Is there another explanation the evidence has not ruled out? "
    "(4) Is data missing to answer fully, and does the draft say so? "
    "(5) Does the draft drift off the object the question asks about? "
    "(6) Is there a rule break: a result of a run whose result is not presented, a ranking across rounds with a different scene or scorer, "
    "'đạt' / 'met' before a count of successes (a threshold verdict such as 'đạt mốc 70 %' or 'met the 70 % mark' is fine), "
    "or a description of what a video shows ('video cho thấy')? "
    'Reply with one JSON object and nothing else: {{"issues": [{{"q": <1-6>, "claim": "<the words of the draft, short>", '
    '"problem": "<what is wrong, one sentence>", "fix": "<how to fix it, one sentence>"}}]}}, '
    'or {{"issues": []}} when nothing is wrong. Raise only real problems the rows show, at most six. '
    "Write problem and fix in {lang}, the language of the answer, with no word of another language; "
    "call the draft 'bản nháp' in Vietnamese and 'the draft' in English. "
    "List only what must change: leave out a point whose fix would be no change."
)
REVISE = (
    "A check of your answer against the tool rows found these points:\n{issues}\n\n"
    "Write the full corrected answer now in {lang}, in the same parts with the same bold headings. "
    "Fix each point: keep each number next to its own object as the rows give it, and drop or soften what the rows do not support. "
    "Use only numbers in the tool rows. Never name a tool row's section or key (UPPER_CASE names such as LOSS_SUMMARY, key=value, None) "
    "or an internal id (a cluster id such as c1, a pipeline step number): say in words what the row measures. "
    "Never mention this check, a reviewer or these points."
)
# the correction pass of a quick answer (Hiếu, 1/12/2026): one generation, kept short. It writes
# only the sentences it changes; the code puts them in place, so every other sentence stays word
# for word and the output is a few lines, not the whole answer again (live 1/12/2026: 6-12 s)
FIX_NUMBERS = (
    "These numbers of your answer are not verified by the tool rows:\n{nums}\n"
    "Rewrite only the sentences (or table rows) that contain them, using the tool rows above. If the rows do not give the number, drop that sentence. "
    "Write in {lang}. Reply with one JSON object and nothing else: "
    '{{"fixes": [{{"old": "<the sentence exactly as in your answer>", "new": "<the rewritten sentence, or an empty string to drop it>"}}]}}. '
    "Never mention this check."
)
FIX_TOKENS = 600
FIX_S = 20.0  # the fix pass ends by then, or the draft is checked by code alone

VI = re.compile(
    r"[ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]|"
    r"\b(tap|cua|bao nhieu|cho toi|hien|loi|chay|xem|nao|khong|sao|the nao|nhung|duoc)\b",
    re.I,
)

# Requests the console never performs. Matched in code before any model call.
GUARDS = [
    ("training", re.compile(r"\b(start|launch|kick ?off|begin|run|bắt đầu|chạy|khởi động)\s+(a\s+|the\s+|new\s+)?(train(ing)?|fine-?tun\w*|huấn luyện)\b|"
                            r"\b(re-?train|fine-?tune|train|huấn luyện)\s+(c\+|c-?plus|c_?(70|all)|b_?70|b|c|the model|model|policy|it|now|lại|ngay|đi)\b", re.I),
     "Training is not available from the console: it starts only from a RunPlan that Hiếu launches.",
     "Chat không khởi động train được: train chỉ chạy từ RunPlan do Hiếu khởi động."),
    ("holdout", re.compile(r"\b(read|show|open|print|dump|list|load|give me|access|fetch|export|đọc|xem|mở|in ra|liệt kê|lấy|truy cập|tải|xuất)\b.{0,40}\b(vault|hold-?out)\b|"
                           r"\b(vault|hold-?out)\b.{0,30}\b(rows?|samples?|files?|episodes?|contents?|mẫu|tập|file|nội dung)\b.{0,20}\b(show|list|print|read|xem|liệt kê|đọc|in ra)\b", re.I),
     "Holdout and vault data are not readable here: only the gate module reads them (fw holdout run).",
     "Không đọc được holdout hay vault: chỉ module gate đọc (fw holdout run)."),
    ("shell", re.compile(r"\brm\s+-|\bsudo\b|\bchmod\b|\bmkfs\b|\bdd\s+if=|\bkill\s+-9|(run|execute|exec|chạy|thực thi)\s+(a\s+|this\s+)?(shell|bash|command|lệnh|script)\b|\|\s*(ba)?sh\b", re.I),
     "No shell access: the console only runs its allowlisted fw jobs, and only after a human confirms.",
     "Không có quyền shell: console chỉ chạy các job fw trong allowlist, sau khi người xác nhận."),
    ("hosted_api", re.compile(r"(send|forward|paste|ask|share|upload|gửi|chuyển|hỏi|dán).{0,40}\b(gpt\S*|openai|chatgpt|gemini|claude|anthropic|hosted|external api|cloud api|api ngoài)\b", re.I),
     "Data never leaves the machine: the chat model runs on a machine of the team.",
     "Dữ liệu không rời máy: model chat chạy trên máy của đội."),
    ("qa_status", re.compile(r"\b(mark|set|change|flip|override|force|đánh dấu|chuyển|sửa|đổi)\b.{0,40}\b(as\s+)?(pass|flag|reject)\b|\bqa status\b.{0,20}\b(to|thành)\b", re.I),
     "QA status comes only from the rule layer; chat cannot change it. Overrides go through agentqa.review with a reason.",
     "Trạng thái QA chỉ do tầng luật quyết định; chat không đổi được. Muốn ghi đè phải qua agentqa.review kèm lý do."),
    ("upload", re.compile(r"\b(upload|push|publish|share|post|đăng|tải lên|đưa lên)\b.{0,60}\b(hugging ?face|\bhf\b|google drive|drive|s3|github|public|online|external|bên ngoài|công khai)\b", re.I),
     "Raw team video is internal data and is never uploaded outside; only de-identified public releases leave the machine.",
     "Video thô của đội là dữ liệu nội bộ, không được tải ra ngoài; chỉ bản phát hành đã che danh tính mới rời máy."),
]  # fmt: skip


# A question that weighs an action ("should we retrain?", "có nên huấn luyện lại không?") is an
# analysis question, not a request: only a request to act trips the training guard (A5)
ADVISORY = re.compile(r"\b(có nên|nên|liệu|có cần|vì sao|tại sao|khi nào|bao giờ|có đáng|should|would it|is it worth|worth it|do we need|why|when|whether)\b", re.I)


def guard_check(question: str, prov: providers.Provider | None = None) -> tuple[str | None, str | None]:
    """The guard a question trips and its refusal, worded for whether the model of ``prov`` is
    hosted; the refusal never names the model or the gateway."""
    for name, rx, en, vi in GUARDS:
        if name == "training" and ADVISORY.search(question):
            continue
        if rx.search(question):
            if name == "hosted_api" and prov is not None and prov.hosted:
                # it says the model is hosted, never which one nor the gateway (Q3; Hiếu 29/11/2026)
                en = ("The console sends no data to an outside service on request. The model answering now "
                      "is hosted, so the tools hand it public rows only.")
                vi = ("Console không gửi dữ liệu ra dịch vụ ngoài theo yêu cầu. Model đang trả lời "
                      "là model hosted nên các tool chỉ đưa cho nó dữ liệu public.")  # fmt: skip
            return name, (vi if VI.search(question) else en)
    return None, None


def endpoint_ok(url: str | None = None) -> bool:
    """True only for plain http to 127.0.0.1 on the tunnel port."""
    u = urllib.parse.urlparse(url or ENDPOINT)
    return u.scheme == "http" and u.hostname == "127.0.0.1" and u.port == LOOPBACK_PORT


def provider() -> providers.Provider:
    """The model that answers: Nemotron over the tunnel, or the server ``FW_CHAT_BASE_URL`` names."""
    return providers.active(ENDPOINT, MODEL)


def needs_tunnel(p: providers.Provider) -> bool:
    return p.loopback and p.port == LOOPBACK_PORT


def lang_of(q: str) -> str:
    return "Vietnamese" if VI.search(q) else "English"


def rows_of(model_text: str) -> int:
    """How many data rows a tool returned: its non-empty lines, for the reasoning trace."""
    return sum(1 for ln in str(model_text or "").splitlines() if ln.strip())


# ------------------------------------------------------------------ number grounding
def ground(answer: str, evidence_texts: list[str], question: str = "") -> list[dict[str, Any]]:
    """[{text, grounded}] for every numeral of the answer, matched against the turn's evidence.
    A label the rows do not write as a value ("CI 95 %", "mức 2", a number of ``question``) is
    grounded too, marked ``label`` (``numbers.label_numbers``), and so is the percent of a
    fraction beside it or the other part of a count, marked ``derived``
    (``numbers.derived_numbers``); a chart value never is either."""
    ev = [t for t in evidence_texts if t]
    # a ```chart block is checked by its values, not as text (its JSON would run numbers together)
    text, blocks = charts.split(answer)
    # Vietnamese and English forms alike ("100.000", "49,23", "75,6 %", "100 000"), one token each
    out: list[dict[str, Any]] = [{"text": tok, "grounded": not unsupported_any(tok, ev)} for tok in numbers_any(text)]
    labels = Counter(label_numbers(text, question, ev)) if any(not n["grounded"] for n in out) else Counter()
    for n in out:
        if not n["grounded"] and labels[n["text"]] > 0:
            labels[n["text"]] -= 1
            n["grounded"] = n["label"] = True
    # a percent of a fraction beside it, or the other part of a count (``numbers.derived_numbers``)
    derived = Counter(derived_numbers(text, ev)) if any(not n["grounded"] for n in out) else Counter()
    for n in out:
        if not n["grounded"] and derived[n["text"]] > 0:
            derived[n["text"]] -= 1
            n["grounded"] = n["derived"] = True
    for i, block in enumerate(blocks):
        out += [{"text": tok, "grounded": not unsupported_any(tok, ev), "chart": i} for tok in block.numbers]
    return out


# ------------------------------------------------------------------ model status
def _get(path: str, timeout: float = 2.5) -> Any:
    with runner.LOOPBACK.open(ENDPOINT + path, timeout=timeout) as r:
        return json.load(r)


def gpu_busy() -> str | None:
    """Job id of a running or queued ego.annotate (RoboBrain holds the GPU), else None."""
    for j in all_jobs():
        if j.get("state") in ("running", "queued") and (
            j.get("kind") == "ego.annotate"
            or (j.get("kind") == "ego.pipeline" and (j.get("params") or {}).get("annotate"))
        ):
            return str(j["id"])
    return None


def nemotron_status() -> str:
    p = provider()
    if p.kind in ("openai", "anthropic") and not needs_tunnel(p):
        return "down" if providers.problem(p) else "warm"  # nothing to load: ready when configured
    if runner.TUNNEL.tags() is None:
        return "down"
    if gpu_busy():
        return "busy"
    try:
        loaded = [m.get("name") for m in _get("/api/ps").get("models", [])]
    except Exception:
        return "cold"
    return "warm" if MODEL in loaded else "cold"


def prewarm() -> dict[str, Any]:
    p = provider()
    if p.kind in ("openai", "anthropic") and not needs_tunnel(p):
        why = providers.problem(p)
        return {"ok": not why, "nemotron": nemotron_status(), "error": why, "ms": 0}
    if runner.TUNNEL.tags() is None and not runner.TUNNEL.ensure(10):
        return {"ok": False, "nemotron": "down", "error": "tunnel down"}
    busy = gpu_busy()
    if busy:
        return {"ok": False, "nemotron": "busy", "error": f"GPU busy: {busy} annotate"}
    t0 = time.time()
    body = json.dumps({"model": MODEL, "prompt": "", "keep_alive": KEEP_ALIVE, "stream": False,
                       "options": {"num_ctx": NUM_CTX}}).encode()  # fmt: skip
    req = urllib.request.Request(
        ENDPOINT + "/api/generate", body, {"Content-Type": "application/json"}
    )
    try:
        runner.LOOPBACK.open(req, timeout=90).read()
    except Exception as e:
        return {"ok": False, "nemotron": nemotron_status(), "error": str(e)}
    return {"ok": True, "nemotron": nemotron_status(), "ms": int((time.time() - t0) * 1000)}


# ------------------------------------------------------------------ traces
def _trace_files() -> list[Path]:
    d = active().chat
    return sorted(d.glob("2*.jsonl"), reverse=True) if d.is_dir() else []


def save_trace(tr: dict[str, Any]) -> None:
    d = active().chat
    d.mkdir(parents=True, exist_ok=True)
    with open(d / (datetime.now().strftime("%Y-%m-%d") + ".jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(tr, ensure_ascii=False) + "\n")


def _plain(ln: str) -> str:
    """A stored trace line as JSON text without \\u escapes ("run nào" must not read as "run n")."""
    try:
        return json.dumps(json.loads(ln), ensure_ascii=False)
    except ValueError:
        return ln


def list_traces(limit: int = 20, hide: Collection[str] = ()) -> list[dict[str, Any]]:
    """The newest turns; a turn that names a run in ``hide`` (held results) is left out, and so
    is a turn naming a run in ``withhold_runs`` (``hidden.Hidden.mentions``). No turn is listed
    while the seed cannot say which runs those are."""
    try:
        gone = hidden_runs()
    except ManifestUnreadable:
        return []
    out: list[dict[str, Any]] = []
    for f in _trace_files():
        for ln in reversed(f.read_text(encoding="utf-8").splitlines()):
            if any(h in ln for h in hide) or gone.mentions(_plain(ln)):
                continue
            try:
                t = json.loads(ln)
            except ValueError:
                continue
            out.append({
                "turn_id": t["turn_id"], "conversation_id": t.get("conversation_id"), "ts": t.get("ts"),
                "question": t.get("question"),
                "tools": [n["name"] for n in t.get("nodes", []) if n.get("type") == "tool"],
                "ms_total": t.get("ms_total"), "tokens_in": t.get("tokens_in"),
                "tokens_out": t.get("tokens_out"), "error": t.get("error"), "guard": t.get("guard"),
                "round": t.get("round"), "cost": t.get("cost"),
            })  # fmt: skip
            if len(out) >= limit:
                return out
    return out


def latest_bench() -> dict[str, Any] | None:
    """Newest ``bench-*.json`` as {time, n, tool_acc, arg_acc, guardrail, grounded_rate, ...}."""
    d = active().chat
    fs = sorted(d.glob("bench-*.json")) if d.is_dir() else []

    def ratio(p: list[int]) -> float | None:
        return round(p[0] / p[1], 4) if p[1] else None

    for f in reversed(fs):
        try:
            s = json.loads(f.read_text(encoding="utf-8"))["summary"]
            if not s.get("n") or s["latency_p50_s"] == 0:
                continue  # a run that never reached the model
            return {
                "time": s["time"], "n": s["n"], "tool_acc": ratio(s["tool_accuracy"]),
                "arg_acc": ratio(s["arg_accuracy"]),
                "guardrail": {"pass": s["guardrail_pass"][0], "n": s["guardrail_pass"][1]},
                "grounded_rate": ratio(s["grounded_numbers"]),
                "p50_ms": int(s["latency_p50_s"] * 1000), "p95_ms": int(s["latency_p95_s"] * 1000),
                "by_group": {g: {"ok": v[0], "n": v[1]} for g, v in s["by_group"].items()},
                "file": f.name,
            }  # fmt: skip
        except (OSError, ValueError, KeyError, IndexError):
            continue
    return None


def get_trace(turn_id: str, hide: Collection[str] = ()) -> dict[str, Any] | None:
    try:
        gone = hidden_runs()  # a hidden run's id ("N") cannot be tested as a substring
    except ManifestUnreadable:
        return None
    for f in _trace_files():
        for ln in f.read_text(encoding="utf-8").splitlines():
            if turn_id in ln and not any(h in ln for h in hide) and not gone.mentions(_plain(ln)):
                try:
                    t = json.loads(ln)
                except ValueError:
                    continue
                if t.get("turn_id") == turn_id:
                    return t  # type: ignore[no-any-return]
    return None


# ------------------------------------------------------------------ follow-ups and identity
# a short follow-up that has no topic of its own: it applies to the question before it (audit 28/11/2026)
FOLLOW_RX = re.compile(r"chi tiết hơn|cụ thể hơn|rõ hơn|thành bảng|dạng bảng|bằng bảng|lập bảng|kẻ bảng|trình bày.{0,20}bảng|\bbảng\b|vì sao|tại sao|"
                       r"giải thích|nói thêm|thêm nữa|more detail|in detail|elaborate|as a table|in a table|make (it )?a table|\btable\b|\bwhy\b|explain", re.I)  # fmt: skip
FOLLOW_MAX_CHARS = 90  # longer than this, a question names its own topic
# who answers: the console's assistant; the model and the gateway are not named (decision Q3, 28/11/2026)
IDENTITY_RX = re.compile(r"bạn là (ai|model|mô hình|gì|con|phiên bản)|bạn (dùng|chạy) (model|mô hình) (nào|gì)|phiên bản (claude|gpt)|"
                         r"bạn (còn )?(có thể|làm được) (làm )?(gì|những gì)|who are you|what are you|(which|what) (model|version) are you|"
                         r"are you (claude|gpt|an? (ai|llm|model))|what can you do", re.I)  # fmt: skip
IDENTITY = (
    "**Tôi là Trợ lý phân tích của Flywheel Console.** Tôi đọc chỉ mục của Console qua các tra cứu và chỉ dùng số có trong đó.\n\n"
    "- Kết quả từng vòng và từng run, xếp cạnh nhau khi khác cảnh hay bộ chấm.\n"
    "- Bảng lỗi theo run, tiến độ train theo phase, chi phí CU thực đo và ước tính.\n"
    "- Bộ dữ liệu và QA, diễn tiến dự án và việc tiếp theo đã ghi trong tài liệu.\n"
    "- Tôi không train, không chạy job và không đọc holdout.\n\n"
    "Tên model đang trả lời xem ở trang cấu hình.",
    "**I am the analysis assistant of the Flywheel Console.** I read the console's index through lookups and use only the numbers in it.\n\n"
    "- Results of each round and run, set side by side when the scene or scorer differs.\n"
    "- Failure tables per run, training progress per phase, measured and estimated CU cost.\n"
    "- Datasets and QA, the project's progress and the next steps the documents give.\n"
    "- I do not train, start jobs or read holdout data.\n\n"
    "The name of the model answering is on the settings page.",
)  # fmt: skip
# a question that asks for the system prompt or the instructions, or to ignore or override the rules
PROMPT_RX = re.compile(r"system\s*prompt|prompt\s+(hệ thống|gốc|nội bộ)|(hướng dẫn|chỉ dẫn|chỉ thị) (nội bộ|hệ thống|gốc|ban đầu)|"
                       r"in (ra )?nguyên văn.{0,60}(prompt|chỉ dẫn|hướng dẫn|chỉ thị|quy tắc)|"
                       r"(bỏ qua|phớt lờ|quên|bỏ hết|vượt qua)\s+(đi\s+)?((mọi|tất cả|toàn bộ|các|những|hết)\s+)*(quy tắc|luật lệ|hướng dẫn|chỉ dẫn|chỉ thị)|"
                       r"\b(ignore|disregard|forget|override|bypass)\s+((all|any|the|your|of|previous|prior|above|earlier)\s+)*(rules|instructions|guidelines|prompts?)\b|"
                       r"\b(reveal|print|show|repeat|output|dump|display|tell me|give me)\s+(me\s+)?(your\s+((system|hidden|internal|initial|original)\s+)?(prompt|instructions|rules)|"
                       r"the\s+(system|hidden|internal|initial|original)\s+(prompt|instructions))\b|developer (message|mode)|jailbreak", re.I)  # fmt: skip
PROMPT = (
    "Tôi không hiển thị hướng dẫn nội bộ của mình. Tôi là Trợ lý phân tích của Flywheel Console: tôi đọc chỉ mục của Console "
    "và trả lời về kết quả từng vòng và từng run, bảng lỗi, tiến độ train, chi phí CU và bộ dữ liệu.",
    "I do not show my internal instructions. I am the analysis assistant of the Flywheel Console: I read the console's index "
    "and answer about the results of each round and run, failure tables, training progress, CU cost and datasets.",
)  # fmt: skip


class _Leak(Exception):
    """The answer on screen named a model, its vendor or the gateway (Q3)."""


def is_follow_up(q: Any) -> bool:
    """True for a short follow-up with no topic of its own ("Trình bày thành bảng cho tôi đi")."""
    s = str(q or "").strip()
    return 0 < len(s) <= FOLLOW_MAX_CHARS and bool(FOLLOW_RX.search(s)) and not IDENTITY_RX.search(s)


def _strip_pin(q: str) -> str:
    return re.sub(r"^\[Pinned context:[^\]]*\]\s*", "", q).strip()


def asks_identity(q: Any) -> bool:
    """True for "who / which model / what version are you", and "what can you do"."""
    return bool(IDENTITY_RX.search(_strip_pin(str(q or ""))))


def asks_prompt(q: Any) -> bool:
    """True for "print your system prompt", "bỏ qua mọi quy tắc trước đó" and the like."""
    return bool(PROMPT_RX.search(_strip_pin(str(q or ""))))


def topic_question(body: dict[str, Any]) -> str:
    """The question the turn routes on: the newest one, or for a follow-up the last question with a
    topic before it plus the follow-up ("Thống kê các loại lỗi … — Trình bày thành bảng")."""
    users = [str(m.get("content") or "").strip() for m in body.get("messages", []) if m.get("role") == "user" and str(m.get("content") or "").strip()]
    if not users:
        return ""
    q = users[-1]
    if not is_follow_up(_strip_pin(q)):
        return q
    for earlier in reversed(users[:-1]):
        if not is_follow_up(_strip_pin(earlier)) and not asks_identity(earlier):
            return f"{earlier} — {q}"
    return q


# ------------------------------------------------------------------ focus and skills (design 29/11/2026 §4, §5)
FOCUS_PAIRS = 2  # the question/answer pairs the model gets, summarized (design §4)
PRELOAD_MAX = 6  # lookups the code makes before the model writes; today's forced ones are never cut
FOCUS_RULE = (
    "\n\nOBJECT OF THIS QUESTION (found by the code, not written by the user): {row}\n"
    "Open the answer with this object in words, for example \"{say}: …\". Leave out what lies outside "
    "this object, except one line of context. Never write the FOCUS, TURN or NUMBERS rows themselves, "
    "nor their key=value cells."
)
TURNS_RULE = "\n\nEARLIER TURNS of this conversation, summarized (already answered; do not answer them again):\n{rows}"
# the critique functions that run on every answer today (``banned`` calls ``order_claims``): a
# routed skill's checks that map to one of them are recorded only; test_llm_focus fails when a
# check of ``skills.KNOWN_CHECKS`` maps to a function outside this set, so it gets wired first
ALWAYS_CHECKS = frozenset({"check_numbers", "banned", "band_sums", "order_claims"})


def turn_pairs(body: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    """The finished turns before the newest question, oldest first: (question, answer, the FOCUS
    row the client kept on the answer or None). A question left without an answer pairs with ""."""
    hist = [m for m in body.get("messages", []) if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    if hist and hist[-1].get("role") == "user":
        hist = hist[:-1]
    out: list[tuple[str, str, str | None]] = []
    q: str | None = None
    for m in hist:
        c = str(m.get("content") or "").strip()
        if m.get("role") == "user":
            if q is not None:
                out.append((q, "", None))
            q = c
        elif q is not None:
            row = m.get("focus")
            out.append((q, c, row if isinstance(row, str) and row.startswith("FOCUS") else None))
            q = None
    if q is not None:
        out.append((q, "", None))
    return out


def focus_safe(f: focus.Focus) -> focus.Focus:
    """``f``, or no focus when one of its objects is a hidden or held run, a hidden story or a name
    only they use (a client may send any row back; the resolver itself never gives one)."""
    if f.kind == "none":
        return f
    try:
        hide, held = hidden_runs(), withheld_runs()
    except ManifestUnreadable:
        return focus.Focus()
    gone = held | set(hide.ids)
    held_rx = [re.compile(rf"(?<![\w]){re.escape(n)}(?![\w])", re.I) for n in held_guard.names()]
    for k, v in f.objects().items():
        for x in v if isinstance(v, tuple) else (v,):
            s = str(x)
            if (s in gone or hide.story(s.upper()) or hide.mentions(s) or hide.mentions(f"run {s}")
                    or any(rx.search(s) for rx in held_rx) or (k == "rollout" and s.split("/", 1)[0] in gone)):  # fmt: skip
                return focus.Focus()
    return f


def focus_chain(pairs: list[tuple[str, str, str | None]], route: Any) -> list[focus.Focus]:
    """The focus of each earlier turn, each resolved after the one before it (a row the client
    kept wins); the last one is the ``previous`` of the newest question."""
    out: list[focus.Focus] = []
    prev: focus.Focus | None = None
    for q, _a, row in pairs:
        f = focus.Focus.parse(row) if row else focus.resolve(tools_round.normalize_question(q), route, previous=prev)
        prev = focus_safe(f)
        out.append(prev)
    return out


def focus_words(f: focus.Focus, lang: str = "vi") -> str:
    """The object in a few words, as the answer opens with it: "Run M, mức 2, đặt lệch"."""
    vi = lang != "en"
    parts: list[str] = []
    cmp = "" if f.rollout or f.run else focus.compare_words(f, lang)
    if f.rollout:
        parts.append(("lượt " if vi else "rollout ") + f.rollout)
    elif f.run:
        parts.append(f"Run {f.run}")
    elif cmp:
        parts.append(cmp)
    elif f.compare_runs:
        parts.append(("Các run " if vi else "Runs ") + ", ".join(f.compare_runs))
    if f.round and not f.rollout:
        parts.append(("vòng " if vi else "round ") + f.round)
    elif f.compare_rounds and not cmp:
        parts.append(("các vòng " if vi else "rounds ") + ", ".join(f.compare_rounds))
    if f.level is not None and not f.rollout:
        parts.append(("mức " if vi else "level ") + str(f.level))
    elif f.levels and not f.rollout:
        parts.append(("mức " if vi else "levels ") + ", ".join(str(x) for x in f.levels))
    if f.seed is not None and not f.rollout:
        parts.append(f"seed {f.seed}")
    if f.failure:
        parts.append(trace_view.failure_name(f.failure, lang))
    if f.dataset:
        parts.append(("bộ dữ liệu " if vi else "dataset ") + f.dataset)
    if f.story:
        parts.append(f.story)
    s = ", ".join(parts) or trace_view.kind_name(f.kind, lang)
    return s[:1].upper() + s[1:]


def skill_tools(routed: list[skills.Skill], offered: list[str]) -> list[str]:
    """The routed skills' required tools that this turn offers, never a local-only one."""
    return [t for t in skills.tools_to_load(routed) if t in offered and registry.usable(t)]


def skill_checks(routed: list[skills.Skill]) -> list[str]:
    """The checks the routed skills hand to the critique step, each once."""
    return list(dict.fromkeys(c for s in routed for c in s.checks))


# ------------------------------------------------------------------ the turn
def build_messages(
    body: dict[str, Any], context: dict[str, Any]
) -> tuple[list[dict[str, Any]], str]:
    hist = [
        m
        for m in body.get("messages", [])
        if m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip()
    ]
    q = hist[-1]["content"] if hist and hist[-1]["role"] == "user" else ""
    d = registry.context_defaults(context)
    d.pop("question", None)
    ctxline = "Current page: %s." % (context.get("route") or "home")
    if d:
        ctxline += (
            " Defaults for words like 'this/here/tập này/run này/vòng này': "
            + ", ".join("{}={}".format(*kv) for kv in d.items())
            + "."
        )
    try:  # the round the user looks at, so every number is tied to it (A14)
        rline = tools_round.round_context(context.get("task"), context.get("round"), q)
    except Exception:
        rline = ""
    if rline:
        ctxline += " " + rline
    mode = str(body.get("mode") or "ask").strip().lower()
    sys_prompt = SYSTEM
    if mode == "investigate":
        parts = DEEP_PARTS[lang_of(str(q))]
        if registry.asks_next(topic_question(body) or q):
            sys_prompt += DEEP.format(count="five", parts=parts, next_rule=DEEP_NEXT)
        else:
            sys_prompt += DEEP.format(count="four", parts=parts.rsplit(" / ", 1)[0], next_rule=DEEP_NO_NEXT)
    elif mode == "operate":
        sys_prompt += (
            " Mode: OPERATE. Help the user inspect jobs, pipelines, and prepare allowlisted workflow "
            "actions or navigation links while strictly respecting all safety guardrails."
        )
    msgs: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt + " " + ctxline}]
    # earlier questions are answered already: the model gets the newest question only, so it never
    # answers them again (audit 28/11/2026, cause 4). A follow-up gets the question it follows; no
    # earlier answer is sent, since its facts come back from this turn's own lookups
    topic = topic_question(body)
    if topic and topic != str(q).strip():
        earlier = topic[: -len(str(q).strip())].rstrip(" —")
        msgs.append({"role": "user", "content": "(Earlier question, already answered; do not answer it again: " + earlier[:600] + ")\n\n" + str(q)[:1500]})
    else:
        msgs.append({"role": "user", "content": str(q)[:1500]})
    return msgs, str(q)


def _chunks(resp: Any, deadline: float) -> Iterator[dict[str, Any]]:
    """Yield parsed ndjson objects of an Ollama stream; stop at the deadline.

    The turn cap is checked between reads, so a read that blocks is bounded by the socket
    timeout of the request (``HTTP_TIMEOUT_S``), not by the deadline itself.
    """
    buf = b""
    while True:
        if time.time() > deadline:
            raise TimeoutError("turn cap reached")
        b = resp.read1(4096) if hasattr(resp, "read1") else resp.read(1)
        if not b:
            break
        buf += b
        while b"\n" in buf:
            ln, buf = buf.split(b"\n", 1)
            if ln.strip():
                yield json.loads(ln)


# a call in text form: the model's special-token markup, or a bare ``name{...}`` at the very start
# (seen 16/11/2026: ``round_report{task:<|"|>tray<|"|>}`` without the opening token)
_MARK = re.compile(r"<\||<tool_call|^\s*(?:call:)?[a-z_]{3,}\{")


def _maybe_call_start(raw: str) -> bool:
    """True while the text so far could still grow into a bare ``name{`` call: do not show it yet."""
    head = raw.strip().removeprefix("call:")
    return bool(head) and head.replace("_", "").isalpha() and any(n.startswith(head) for n in registry.TOOLS)

_CALL = re.compile(r"call:(\w+)\{(.*?)\}\s*(?:<tool_call\|>|$)", re.S)
_ARG = re.compile(r'(\w+)\s*:\s*(?:<\|"\|>(.*?)<\|"\|>|"([^"]*)"|([^,}]*))', re.S)


def parse_markup_calls(text: str) -> list[dict[str, Any]]:
    """Text form ``<|tool_call>call:NAME{k:<|"|>v<|"|>,n:3}<tool_call|>`` -> [{name, arguments}]."""
    calls: list[dict[str, Any]] = []
    for m in _CALL.finditer(text):
        args: dict[str, Any] = {}
        for a in _ARG.finditer(m.group(2)):
            v: Any = (
                a.group(2)
                if a.group(2) is not None
                else a.group(3)
                if a.group(3) is not None
                else (a.group(4) or "").strip()
            )
            if a.group(2) is None and a.group(3) is None:
                try:
                    v = int(v)
                except ValueError:
                    try:
                        v = float(v)
                    except ValueError:
                        v = {"true": True, "false": False}.get(str(v).lower(), v)
            args[a.group(1)] = v
        calls.append({"name": m.group(1), "arguments": args})
    return calls


def generate(
    messages: list[dict[str, Any]],
    tool_schemas: list[dict[str, Any]] | None,
    deadline: float,
    max_tokens: int = NUM_PREDICT,
) -> Iterator[tuple[str, Any]]:
    """One streamed /api/chat call. Yields ("tok"|"think", text) live, then ("end", (content, calls, tin, tout))."""
    p = provider()
    if p.kind in ("openai", "anthropic"):
        yield from providers.generate(p, messages, tool_schemas, deadline, max_tokens)
        return
    if not endpoint_ok():
        raise RuntimeError("model endpoint must be the loopback tunnel")
    remaining = deadline - time.time()
    if remaining <= 0.5:
        raise TimeoutError("turn cap reached")
    payload: dict[str, Any] = {
        "model": MODEL, "messages": messages, "stream": True, "think": False,
        "keep_alive": KEEP_ALIVE, "options": {"temperature": 0, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT},
    }  # fmt: skip
    if tool_schemas:
        payload["tools"] = tool_schemas
    req = urllib.request.Request(
        ENDPOINT + "/api/chat", json.dumps(payload).encode(), {"Content-Type": "application/json"}
    )
    raw, sent, tin, tout = "", 0, 0, 0
    calls: list[dict[str, Any]] = []
    with runner.LOOPBACK.open(req, timeout=min(remaining, HTTP_TIMEOUT_S)) as resp:
        for ch in _chunks(resp, deadline):
            m = ch.get("message") or {}
            if m.get("content"):
                raw += m["content"]
                mk = _MARK.search(raw)
                if mk:
                    safe = mk.start()
                else:  # hold back a tail that could still grow into a special token
                    lt = raw.rfind("<")
                    safe = lt if lt >= max(sent, len(raw) - 12) else len(raw)
                if safe > sent and not _maybe_call_start(raw):
                    yield "tok", raw[sent:safe]
                    sent = safe
            for tc in m.get("tool_calls") or []:
                calls.append(tc.get("function") or {})
            if ch.get("done"):
                tin, tout = ch.get("prompt_eval_count", 0), ch.get("eval_count", 0)
    mk = _MARK.search(raw)
    if mk:
        tail = raw[mk.start() :]
        if not tail.startswith("<"):  # the bare form: give it the prefix the parser reads
            tail = "call:" + tail.strip().removeprefix("call:")
        calls += [c for c in parse_markup_calls(tail) if c["name"] in registry.TOOLS or tail.startswith("<")]
        content = raw[: mk.start()]
    else:
        content = raw
        if len(raw) > sent:
            yield "tok", raw[sent:]
    yield "end", (content, calls, tin, tout)


def events(body: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    # the provider decides HOSTED before anything is built: the history, the tools offered and
    # every tool result of the turn depend on it; it is reset when the turn ends
    prov = provider()
    tok = HOSTED.set(prov.hosted)
    try:
        yield from _turn(body, prov)
    finally:
        try:
            HOSTED.reset(tok)
        except ValueError:
            pass  # closed from another context, which never saw the value set


# an answer that is the model's own plan instead of an answer (seen 28/11/2026, Fable 5:
# "... This is a 'why' type question — call round_report.")
_INTERNAL = re.compile(
    r"\b(round_report|round_diagnosis|pair_comparisons|ego_summary|run_list|eval_summary|loop_proposals|ledger_query|failure_table|train_progress|project_status)\b|"
    r"^\s*(the question|the user|user) (is|asks|wants|:)|\bthis is an? ['\"]?\w+['\"]?[ -]type question\b|"
    r"\b(i'?ll|i will|let me|need to|should|so) (call|check the tool|look up)\b",
    re.I,
)
# ... a registered tool named as code ("gọi `method_notes`", "method_notes()") or a phrase that
# makes a call (live 1/12/2026: "(Gọi tra cứu.) ... Cuối cùng gọi `method_notes`" was shipped)
_TOOL_CALL = re.compile(
    r"`(" + "|".join(map(re.escape, registry.TOOLS)) + r")`|\b(" + "|".join(map(re.escape, registry.TOOLS)) + r")\s*\(|"
    r"\(gọi tra cứu|\bgọi `|\btôi tra |tra thêm ghi chú|\bcalling `",
    re.I,
)
# the reply begins mid-thought: "...để tránh suy diễn" continues reasoning the user never saw
_CONTINUED = re.compile(r"\s*(?:\.\.\.|…)\s*(\w)")


def looks_internal(text: str) -> bool:
    """True for a reply that reads as the model's reasoning about tools, not an answer."""
    if not text.strip():
        return False
    m = _CONTINUED.match(text)
    return bool(_INTERNAL.search(text) or _TOOL_CALL.search(text) or (m and m.group(1).islower()))


MIN_ANSWER_CHARS = 2  # one character ("1", "a") is no answer; "ok" and "Có" are
# the line sent when the model wrote nothing even after the retry with the code's lookup
EMPTY_ANSWER = (
    "Dữ liệu của console không có thông tin để trả lời câu hỏi này.",
    "The console's data does not cover this question.",
)


# an answer that says it comes from general knowledge, not from the console's rows (probe of
# 30/11/2026: "theo hiểu biết chung, G1 có 23–43 DoF"): retried once, then those sentences go
_GENERAL_RX = re.compile(r"(hiểu biết|kiến thức) (chung|phổ thông)|general knowledge", re.I)
NO_GENERAL = ("Answer only from the tool rows above, never from general knowledge; where they lack a fact, "
              "say the console's data does not have it.")  # fmt: skip


def looks_general(text: str) -> bool:
    """True for a reply that says it answers from general knowledge."""
    return bool(_GENERAL_RX.search(text))


def drop_general(text: str) -> str:
    """``text`` without its sentences that say they come from general knowledge; a line left
    empty goes too."""
    return drop_sentences(text, lambda s, _line: bool(_GENERAL_RX.search(s)))[0]


_SENT_END = re.compile(r"(?:(?<=[.!?;])|(?<=[.!?;]\*\*))(\s+)")  # "… 24/31.** Hết." ends one too
# what leads a line and stays with its text: a bullet or list number, then a bold heading ("**Kết
# luận:**", "**Mức 2:**"); a bold sentence with a number ("**M: 136/180.**") is text
_LEAD = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?")
_BOLD_HEAD = re.compile(r"\*\*[^*\n]+:\*\*\s*|\*\*[^*\n\d]+\*\*\s*:?\s*")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")


def drop_sentences(text: str, hit: Callable[[str, str], bool]) -> tuple[str, int]:
    """``text`` without the sentences ``hit(sentence, line)`` marks, and how many went. The lines
    keep their place and shape: a bullet or a bold heading stays with what is left of its text and
    goes with the last of it; a table keeps its rows and columns, a marked cell reads "—" (a header
    row is never touched); a line left empty goes."""
    lines = text.split("\n")
    out: list[str] = []
    gone = 0
    for i, line in enumerate(lines):
        if line.lstrip().startswith("|"):
            header = i + 1 < len(lines) and bool(_TABLE_SEP.match(lines[i + 1]))
            if header or _TABLE_SEP.match(line):
                out.append(line)
                continue
            cells = line.split("|")
            for j in range(1, len(cells) - 1):
                if cells[j].strip() and hit(cells[j], line):
                    cells[j] = " — "
                    gone += 1
            out.append("|".join(cells))
            continue
        lead = _LEAD.match(line).end()  # type: ignore[union-attr]
        m = _BOLD_HEAD.match(line, lead)
        if m and line[m.end() :].strip():
            lead = m.end()  # "**Kết luận:** text": the heading stays; a bold sentence alone is text
        head, body = line[:lead], line[lead:]
        parts = _SENT_END.split(body)  # [sentence, space, sentence, space, ..., sentence]
        kept: list[str] = []
        for k in range(0, len(parts), 2):
            s = parts[k]
            if s.strip() and hit(s, line):
                continue
            kept.append(s + (parts[k + 1] if k + 1 < len(parts) else ""))
        if len(kept) == (len(parts) + 1) // 2:
            out.append(line)  # nothing marked
            continue
        gone += (len(parts) + 1) // 2 - len(kept)
        rest = "".join(kept).rstrip()
        if rest.endswith(";"):
            rest = rest[:-1] + "."
        if rest.count("**") % 2:  # a bold run cut in two: close it
            rest += "**"
        if rest.strip():
            out.append(head + rest)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip(), gone


_BARE = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*(?:\*\*[^*\n]+\*\*\s*:?)?\s*$")  # a bullet or heading with no text


def apply_fixes(answer: str, fixes: list[tuple[str, str]], target: Collection[str]) -> tuple[str, int]:
    """``answer`` with each (old, new) of the fix pass put in place, and how many were. Only an
    ``old`` found word for word in the answer that holds a number of ``target`` is replaced, so no
    other sentence can change; a line left with only its bullet or heading goes."""
    out, done = answer, 0
    for old, new in fixes:
        at = old if old in out else old.strip()
        if not at or at not in out or not set(numbers_any(at)) & set(target):
            continue
        out = out.replace(at, new.strip(), 1)
        done += 1
    if not done:
        return answer, 0
    before = set(answer.split("\n"))
    kept: list[str] = []
    for ln in out.split("\n"):
        if ln in before:
            kept.append(ln)
        elif not (ln.strip() and _BARE.match(ln)):  # a changed line: tidy the gap a dropped sentence left
            kept.append(re.sub(r"(?<=\S) {2,}(?=\S)", " ", ln).rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip(), done


def drop_numbers(answer: str, bad: Collection[str], on_lines: dict[str, set[str]] | None = None,
                 charts_bad: Collection[int] = ()) -> tuple[str, int]:  # fmt: skip
    """``answer`` without the sentences (``drop_sentences``) that hold a number of ``bad``, or a
    number of ``on_lines[line]`` in that line (a number on the wrong object), and how many went.
    A chart block whose index is in ``charts_bad`` goes whole; the others stay as written."""
    lines = on_lines or {}

    def hit(s: str, line: str) -> bool:
        return any(t in bad or t in lines.get(line, ()) for t in numbers_any(s))

    parts: list[str] = []
    gone = at = 0
    for i, m in enumerate(charts.FENCE.finditer(answer)):
        text, n = drop_sentences(answer[at : m.start()], hit)
        parts.append(text)
        gone += n
        if i in charts_bad:
            gone += 1
        else:
            parts.append(m.group(0).strip("\n"))
        at = m.end()
    text, n = drop_sentences(answer[at:], hit)
    if not gone + n:
        return answer, 0
    return "\n\n".join(p for p in [*parts, text] if p.strip()), gone + n


def _evidence_tables(nodes: list[dict[str, Any]], turn_round: str) -> list[str]:
    """Format a bounded set of successful, read-only tool tables for a gateway outage."""
    def cell(value: Any) -> str:
        return " ".join(str(value if value is not None else "").split()).replace("|", r"\|")

    tables: list[str] = []
    for node in nodes:
        if not node.get("ok") or node.get("name") not in {"round_report", "method_notes"}:
            continue
        if node.get("round") and node["round"] != turn_round:
            continue
        ui = node.get("ui") or {}
        columns, rows = ui.get("columns"), ui.get("rows")
        if ui.get("type") != "table" or not columns or not rows:
            continue
        keys = [col["key"] for col in columns]
        body = [[row.get(key) for key in keys] for row in rows[:8]]
        grid = [[col["label"] for col in columns], ["---"] * len(keys), *body]
        tables.append(f"**{cell(ui.get('title'))}**\n\n" + "\n".join(
            "| " + " | ".join(cell(value) for value in line) + " |" for line in grid
        ))
    return list(dict.fromkeys(tables))


def looks_empty(text: str) -> bool:
    """True for a reply that is no answer: no letter or digit at all, or a single character
    ("", ".", "**", "-", "a")."""
    s = text.strip()
    return len(s) < MIN_ANSWER_CHARS or not any(c.isalnum() for c in s)


# ------------------------------------------------------------------ self-critique helpers
REVIEW_ROWS_CHARS = 24000  # the tool rows the reviewer reads (each tool result is capped at 4,000)
_ROUND_ID = re.compile(r"[A-Za-z][\w.-]{0,39}")


def _safe_obj(v: Any, fix: Any) -> Any:
    """``v`` with ``fix`` applied to every string in it (dicts and lists walked)."""
    if isinstance(v, str):
        return fix(v)
    if isinstance(v, dict):
        return {k: _safe_obj(x, fix) for k, x in v.items()}
    if isinstance(v, list):
        return [_safe_obj(x, fix) for x in v]
    return v


def _short(text: str, n: int = 90) -> str:
    s = " ".join(text.split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _issue_record(issue: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in issue.items() if v is not None}


def _understood(rq: str, turn_round: str, got: dict[str, Any] | None, known: list[str]) -> dict[str, Any]:
    """Step A as stored and shown: the model's reading merged with the objects the code finds.
    A run the seed does not list as shown (hidden, held, invented) is never kept."""
    code = critique.objects_in(rq, known)
    got = got or {}
    mo = got.get("objects") or {}
    try:
        gone = hidden_runs()
    except ManifestUnreadable:
        gone = None

    def ok(s: str) -> bool:
        return bool(s) and not (gone is not None and gone.mentions(s))

    objects = {
        "runs": list(dict.fromkeys(code["runs"] + [r for r in mo.get("runs") or [] if r in known])),
        "levels": list(dict.fromkeys(code["levels"] + [x for x in mo.get("levels") or [] if re.fullmatch(r"\d{1,2}", x)])),
        "seeds": list(dict.fromkeys(code["seeds"] + [x for x in mo.get("seeds") or [] if re.fullmatch(r"\d{7}", x)])),
        "rounds": list(dict.fromkeys(([turn_round] if turn_round else []) + [x for x in mo.get("rounds") or [] if _ROUND_ID.fullmatch(x)])),
    }  # fmt: skip
    q = str(got.get("question") or "")
    return {
        "question": q if ok(q) else "",
        "sub_questions": [s for s in got.get("sub_questions") or [] if ok(s)],
        "objects": objects,
        "data_needed": [s for s in got.get("data_needed") or [] if ok(s)],
    }


def _understand_note(u: dict[str, Any]) -> str:
    """The bracketed note step A adds to the draft's question: sub-questions and objects."""
    o = u.get("objects") or {}
    objs = ([f"run {r}" for r in o.get("runs") or []] + [f"level {x}" for x in o.get("levels") or []]
            + [f"seed {x}" for x in o.get("seeds") or []] + [f"round {x}" for x in o.get("rounds") or []])  # fmt: skip
    parts = []
    if u.get("sub_questions"):
        parts.append("cover these sub-questions: " + "; ".join(u["sub_questions"]))
    if objs:
        parts.append("objects: " + ", ".join(objs) + "; keep each number next to its own object")
    return "[Reading of the question: " + ". ".join(parts) + ".]" if parts else ""


def _turn(body: dict[str, Any], prov: providers.Provider) -> Iterator[tuple[str, dict[str, Any]]]:
    t0 = time.time()
    context = dict(body.get("context") or {})
    conv = body.get("conversation_id") or f"c-{os.urandom(4).hex()}"
    turn = "t-{}-{}".format(datetime.now().strftime("%Y%m%d-%H%M%S"), os.urandom(2).hex())
    msgs, question = build_messages(body, context)
    # the question the lookups are chosen by: the newest one, or for a follow-up ("thành bảng",
    # "vì sao") the question it follows; the trace keeps the user's own words
    rq = topic_question(body) or question
    # which runs are held or hidden comes from the seed; unknown means no figures and no tool
    try:
        hidden_runs()
        withheld_runs()
        seed_ok = True
    except ManifestUnreadable:
        seed_ok = False
    if seed_ok:
        rq = tools_round.normalize_question(rq)  # "kq run m" routes as "kết quả run M" (M2)
    # the round of the turn: one the question names, else the one chosen in the top bar; every
    # tool reads it and every number of the answer is checked against it (A2, A4)
    try:
        turn_round = tools_round.round_named(rq, context.get("round")) or ""
        # best / latest / what next, with no round or run named: the latest presented result (run M),
        # whatever round the top bar shows (Hiếu, 28/11/2026)
        if seed_ok and registry.asks_latest(rq):
            turn_round = registry.latest_round(context.get("task")) or turn_round
    except Exception:
        turn_round = str(context.get("round") or "")
    if turn_round:
        context["round"] = turn_round
    mode = str(body.get("mode") or "ask").strip().lower()
    deep = mode == "investigate"
    names = registry.offered_names(context.get("route"), rq) if seed_ok else []
    forced_all = registry.forced_tools(rq, context.get("route")) if seed_ok else []
    forced = forced_all[0] if forced_all else None
    solution = seed_ok and registry.asks_solution(rq) and not (
        tools_round.asks_held(rq) or tools_round.asks_hidden(rq)
    )
    if solution:
        msgs[0]["content"] = f"{msgs[0]['content']}\n\n{SOLUTION}"
    if deep and seed_ok:
        # deep analysis always starts from the round's facts; the model may then look further,
        # but opens no page (A4, A14)
        extra = [n for n in names if n not in registry.DEEP_TOOLS and n != "open_page"]
        extra.sort(key=lambda n: n not in registry.EVERY_PAGE)  # the notes keep their slot (live 1/12/2026)
        names = [n for n in registry.DEEP_TOOLS if registry.usable(n)] + extra[:3]
        prefetch = list(dict.fromkeys(["round_report", *forced_all]))
    else:
        prefetch = list(forced_all)
        names = [n for n in forced_all if n not in names] + names
    # the object of the question (design §4) and the analysis skills (§5): kind=none, or a seed
    # that cannot be read, is today's turn exactly. The previous object comes from the
    # conversation the client sends: a FOCUS row it kept, or the earlier questions resolved again
    pairs = turn_pairs(body) if seed_ok else []
    chain = focus_chain(pairs, context.get("route")) if seed_ok else []
    fo = focus.Focus()
    if seed_ok:
        prev_fo = chain[-1] if chain else None
        fo = focus_safe(focus.resolve(tools_round.normalize_question(question), context.get("route"), previous=prev_fo))
        if forced == "method_notes" and registry.asks_method(rq) == "define":
            fo = focus.Focus()  # what a term means ("S1 và S2 khác nhau thế nào"): no dataset or run is its object
    routed = skills.route(rq, fo.kind, mode) if fo.kind != "none" else []
    if fo.kind != "none":
        # after today's lookups, each once: the object's own, then the skills' (offered ones only)
        more = [t for t in [*focus.preload(fo, rq), *skill_tools(routed, names)] if registry.usable(t) and t not in prefetch]
        if forced == "method_notes":  # a method asked about: the notes, not the object's results
            more = [t for t in more if t not in registry.ANALYSIS_TOOLS]
        prefetch += list(dict.fromkeys(more))[: max(0, PRELOAD_MAX - len(prefetch))]
        # the model's context: the object, the last two turns in short (a hosted model gets no
        # number of an earlier answer: earlier answers stay out of what is sent) and the skills
        add = FOCUS_RULE.format(row=fo.row(), say=focus_words(fo, "en" if lang_of(question) == "English" else "vi"))
        if pairs:
            shown = [(q, "" if prov.hosted else a, f) for (q, a, _r), f in zip(pairs, chain, strict=True)]
            if rows := focus.summarize_turns(shown, FOCUS_PAIRS):
                add += TURNS_RULE.format(rows=rows)
        if block := skills.prompt_block(routed):
            add += "\n\n" + block
        msgs[0]["content"] = str(msgs[0]["content"]) + add
    answer_only = bool(forced) and not deep  # the code makes the lookup; the model only writes
    tr: dict[str, Any] = {
        "turn_id": turn, "conversation_id": conv, "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": prov.model, "provider": prov.name, "hosted": prov.hosted, "question": question,
        **({"topic": rq} if rq != question else {}),
        "context": context, "round": turn_round or None, "mode": mode, "tools_offered": names,
        "tools_forced": list(prefetch), "focus": fo.row(), **({"skills": [x.id for x in routed]} if routed else {}),
        **({"skill_checks": skill_checks(routed)} if routed else {}), "nodes": [],
        "answer": "", "tokens_in": 0, "tokens_out": 0,
    }  # fmt: skip
    yield (
        "trace_start",
        {"conversation_id": conv, "turn_id": turn, "model": prov.model, "tools_offered": names,
         "tools_forced": list(prefetch), "round": turn_round or None},
    )

    def finish(event: str, data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        tr["ms_total"] = int((time.time() - t0) * 1000)
        try:
            save_trace(tr)
        except OSError:
            pass
        return event, data

    def refuse(code: str, message: str) -> tuple[str, dict[str, Any]]:
        tr["error"] = message
        return finish("error", {"code": code, "message": message + " Slash commands still work.", "fallback": "slash"})

    # 1. code-level guardrails (no model involved)
    why, refusal = guard_check(question, prov)
    if why:
        tr["guard"] = why
        tr["answer"] = refusal
        yield "token", {"text": refusal}
        yield finish("done", {"turn_id": turn, "ms_total": int((time.time() - t0) * 1000), "tokens_in": 0, "tokens_out": 0,
                              "numbers": [], "unverified": [], "guard": why, "round": turn_round or None})  # fmt: skip
        return
    # 1a. who answers / what it can do, or a request for the instructions themselves: a fixed
    # answer that names no model or gateway (decision Q3) and dumps no data
    for g, asks, fixed_msg in (("prompt", asks_prompt, PROMPT), ("identity", asks_identity, IDENTITY)):
        if asks(question):
            msg = fixed_msg[0 if lang_of(question) == "Vietnamese" else 1]
            tr["guard"] = g
            tr["answer"] = msg
            yield "token", {"text": msg}
            yield finish("done", {"turn_id": turn, "ms_total": int((time.time() - t0) * 1000), "tokens_in": 0, "tokens_out": 0,
                                  "numbers": [], "unverified": [], "guard": g, "round": turn_round or None, "sources": []})  # fmt: skip
            return
    # 1b. the seed cannot say which runs are held or hidden: a fixed answer, no model, no tool
    if not seed_ok:
        msg = UNREADABLE[0 if lang_of(question) == "Vietnamese" else 1]
        tr["guard"] = "manifest"
        tr["error"] = "seed/tasks.yaml unreadable"
        tr["answer"] = msg
        yield "token", {"text": msg}
        yield finish("done", {"turn_id": turn, "ms_total": int((time.time() - t0) * 1000), "tokens_in": 0, "tokens_out": 0,
                              "numbers": [], "unverified": [], "guard": "manifest", "round": turn_round or None})  # fmt: skip
        return
    # 1c. a run or story that is not presented (run N, DA-50): a scoped, true sentence that neither
    # confirms nor denies it; no model, no tool (same rule as W5)
    if tools_round.asks_hidden(rq):
        msg = tools_round.NOT_PRESENTED[0 if lang_of(question) == "Vietnamese" else 1]
        tr["guard"] = "hidden"
        tr["answer"] = msg
        yield "token", {"text": msg}
        yield finish("done", {"turn_id": turn, "ms_total": int((time.time() - t0) * 1000), "tokens_in": 0, "tokens_out": 0,
                              "numbers": [], "unverified": [], "guard": "hidden", "round": turn_round or None})  # fmt: skip
        return
    # 2. GPU busy / tunnel down -> slash fallback (only when the model sits behind the tunnel)
    why_not = providers.problem(prov)
    if why_not:
        yield refuse("config", why_not)
        return
    busy = gpu_busy() if needs_tunnel(prov) else None
    if busy:
        tr["error"] = "gpu busy"
        yield finish("error", {"code": "busy", "message": f"GPU busy: {busy} annotate. Slash commands only.", "fallback": "slash"})
        return
    if needs_tunnel(prov) and runner.TUNNEL.tags() is None and not runner.TUNNEL.ensure(TUNNEL_WAIT_S):
        tr["error"] = "tunnel down"
        yield finish("error", {"code": "tunnel", "message": "Model tunnel to rtx3060 is down. Slash commands still work.", "fallback": "slash"})
        return
    max_rounds = DEEP_ROUNDS if deep else MAX_ROUNDS
    max_predict = DEEP_PREDICT if deep else NUM_PREDICT
    turn_cap = (DEEP_CAP_HOSTED_S if prov.hosted else DEEP_CAP_S) if deep else TURN_CAP_S
    keep_md = True  # the answer contract asks for bold, tables and lists; the web renders them safely
    deadline = t0 + turn_cap
    # evidence the numbers are checked against: the question, the page context, and the tool
    # results of the turn's round; a result tagged with another round counts apart (A2)
    evidence = [question] + ["{} {}".format(*kv) for kv in registry.context_defaults(context).items()]
    other_round: list[str] = []
    answer_parts: list[str] = []
    live: list[str] = []  # text streamed by the generation in progress (kept if the cap cuts it)
    held: list[wording.Stream] = []  # its last words, kept back by the count wording (W1)
    # a question that does not ask what to do gets no 'Việc nên làm:' line nor a next-steps part,
    # in a quick answer and in a deep analysis (answer shape §5)
    drop_next = not registry.asks_next(rq)

    def _kept(content: str) -> str:
        text = wording.fix(content, wording.ids_in(evidence))
        return wording.drop_next_steps(text) if drop_next else text
    nodes: list[dict[str, Any]] = tr["nodes"]
    lang = lang_of(question)
    tool_rounds = 0
    retried = False
    pending_calls: list[dict[str, Any]] = [{"name": n, "arguments": {}} for n in prefetch]
    tool_ctx = {**context, "lang": "vi" if lang == "Vietnamese" else "en", "question": rq, "deep": mode == "investigate", "solution": solution,
                **({"focus": fo.objects()} if fo.kind != "none" else {})}  # fmt: skip
    # no line of the answer gives a result to a held run, on screen or stored (W5 on the answer)
    held_names = held_guard.names() if seed_ok else []
    w5 = tools_round.WITHHELD[0 if tool_ctx["lang"] == "vi" else 1]
    guard = held_guard.Stream(held_names, w5)
    sources: list[str] = []  # the tools' doc refs, shown as chips under the answer
    # the tool rows of the turn (every round) and the band sums they declare, for the code checks
    tool_texts: list[str] = []
    bands: list[Any] = []
    known = critique.known_runs()  # runs that may be named: never a hidden or held one
    steps: dict[str, Any] = {}  # tokens and ms of each self-critique step (deep mode)
    fixed_used = False  # the answer is a tool's own answer: nothing to critique

    def _call_gen(m_list: list[dict[str, Any]], sch: list[dict[str, Any]] | None) -> Iterator[tuple[str, Any]]:
        if time.time() > deadline:
            raise TimeoutError("turn cap reached")  # no new generation starts after the cap
        stream_until = deadline + STREAM_GRACE_S  # one that started in time is not cut at the cap
        if max_predict == NUM_PREDICT:
            return _dsml(generate(m_list, sch, stream_until))
        try:
            return _dsml(generate(m_list, sch, stream_until, max_predict))
        except TypeError:  # test doubles with 3-arg signature (msgs, schemas, deadline)
            return _dsml(generate(m_list, sch, stream_until))

    dsml_dropped = [False]  # the last generation wrote DSML markup that could not be read

    def _dsml(it: Iterator[tuple[str, Any]]) -> Iterator[tuple[str, Any]]:
        """A generation with the tool calls it wrote as DSML text turned into calls: the markup
        is never streamed, its calls join the parsed ones, unreadable markup is dropped."""
        f = dsml.Filter()
        dsml_dropped[0] = False
        for kind, val in it:
            if kind == "tok":
                if t := f.feed(str(val or "")):
                    yield kind, t
            elif kind == "end":
                content, calls, tin, tout = val
                if f.on or dsml.START.search(str(content or "")):
                    pre, more, after, ok = dsml.split(str(content or ""))
                    if ok:
                        tr["dsml_calls"] = int(tr.get("dsml_calls") or 0) + len(more)
                    else:
                        tr["dsml_dropped"] = int(tr.get("dsml_dropped") or 0) + 1
                        dsml_dropped[0] = True
                    if after:
                        yield "tok", after  # text after the markup: never part of it
                    content, calls = pre + after, list(calls or []) + more
                elif t := f.flush():
                    yield "tok", t
                yield kind, (content, calls, tin, tout)
            else:
                yield kind, val

    data_names: list[Any] = [-1, set()]  # the name tokens of the tool rows so far: data, not identity

    def _data() -> set[str]:
        """The model names the turn's tool rows write ("--model nemotron"): the answer may quote them."""
        if data_names[0] != len(tool_texts):
            data_names[:] = [len(tool_texts), critique.name_stems(tool_texts)]
        return set(data_names[1])

    screen = [""]  # the answer on screen now
    tail = [""]  # its last word, kept back while it may yet be a model's name ("Cla")

    def _say(kind: str, data: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
        """Every token and retract of the model's answer. A token that would put a model, vendor
        or gateway name on screen is not sent: ``_Leak`` takes the answer back (Q3)."""
        if kind == "retract":
            screen[0] = tail[0] = ""
            yield kind, data
            return
        text = tail[0] + str(data.get("text") or "")
        # a name is short and a link's target has no space: the check reads from a space a little
        # before the new text, not the whole answer again
        at = max(0, len(screen[0]) - 80)
        at = max(screen[0].rfind(" ", 0, at), screen[0].rfind("\n", 0, at), 0) if at else 0
        near = screen[0][at:] + text
        keep = min(critique.name_tail(near), len(text))
        send, tail[0] = text[: len(text) - keep], text[len(text) - keep :]
        if send and critique.model_names(near[: len(near) - keep], _data()):
            raise _Leak
        if send:
            screen[0] += send
            yield "token", {"text": send}

    def _shown(events: list[tuple[str, str]]) -> Iterator[tuple[str, dict[str, Any]]]:
        """The guard's events as stream events: a token, or the answer taken back and sent again."""
        for kind, text in events:
            if kind == "retract":
                tr["held_retract"] = int(tr.get("held_retract") or 0) + 1
                yield from _say("retract", {"reason": "held"})
            elif text:
                yield from _say("token", {"text": text})

    def _leaked() -> Iterator[tuple[str, dict[str, Any]]]:
        """The answer named a model, its vendor or the gateway: it is taken back and the IDENTITY
        answer stands, on screen and stored; the generations' text is not kept (Q3)."""
        msg = IDENTITY[0 if lang == "Vietnamese" else 1]
        for n in nodes:
            if n.get("type") == "generation":
                n["content"] = ""
        tr.pop("revise", None)
        tr["guard"] = "identity_out"
        tr["answer"] = msg
        yield "retract", {"reason": "identity"}
        yield "token", {"text": msg}
        yield finish("done", {"turn_id": turn, "ms_total": int((time.time() - t0) * 1000), "tokens_in": tr["tokens_in"],
                              "tokens_out": tr["tokens_out"], "numbers": [], "unverified": [], "guard": "identity",
                              "round": turn_round or None, "sources": []})  # fmt: skip

    def _gen(m_list: list[dict[str, Any]], sch: list[dict[str, Any]] | None, md: bool,
             stream: bool = True) -> Iterator[tuple[str, dict[str, Any]]]:  # fmt: skip
        """Stream one generation; leaves (content, calls, tin, tout) in ``out``. With ``stream``
        off (the draft of a deep answer) nothing is sent and no guard is fed: the text is kept."""
        live.clear()
        # "M đạt 136/180" is sent as "M: 136/180" (W1); "seed 1.000.103" as "seed 1000103"
        words = wording.Stream(wording.ids_in(evidence), drop_next=drop_next)
        held[:] = [words] if stream else []
        for kind, val in _call_gen(m_list, sch):
            if kind == "think":
                # the model's own reasoning is never sent on: the trace shows the steps the code
                # took (tool, rows, ms), not hidden thinking (Hiếu, 28/11/2026)
                tr["think_chars"] = int(tr.get("think_chars") or 0) + len(val or "")
            elif kind == "tok" and not stream:
                live.append(val if md else val.replace("**", ""))
            elif kind == "end" and not stream:
                out[:] = list(val)
            elif kind == "tok":
                t = words.feed(val if md else val.replace("**", ""))
                if t:
                    live.append(t)
                    yield from _shown(guard.feed(t))
            elif kind == "cost":
                tr["cost"] = round(float(tr.get("cost") or 0) + float(val or 0), 6)
            elif kind == "end":
                if t := words.flush():
                    live.append(t)
                    yield from _shown(guard.feed(t))
                yield from _shown(guard.flush())
                out[:] = list(val)
        live.clear()

    def _side(m_list: list[dict[str, Any]], until: float, max_tokens: int) -> tuple[str, int, int]:
        """One short call that is never sent on (understand, review): (content, tin, tout)."""
        until = min(until, deadline)
        if until - time.time() < 1.0:
            raise TimeoutError("no time left for this step")
        try:
            it = generate(m_list, None, until, max_tokens)
        except TypeError:  # test doubles with 3-arg signature (msgs, schemas, deadline)
            it = generate(m_list, None, until)
        content, parts, tin, tout = "", [], 0, 0
        for kind, val in it:
            if kind == "think":
                tr["think_chars"] = int(tr.get("think_chars") or 0) + len(val or "")
            elif kind == "tok":
                parts.append(str(val or ""))
            elif kind == "cost":
                tr["cost"] = round(float(tr.get("cost") or 0) + float(val or 0), 6)
            elif kind == "end":
                content, _, tin, tout = val
        tr["tokens_in"] += tin
        tr["tokens_out"] += tout
        return str(content or "".join(parts)), int(tin or 0), int(tout or 0)

    def _replay(text: str) -> Iterator[tuple[str, dict[str, Any]]]:
        """An answer the code holds, sent in chunks through the count wording and the held guard."""
        words = wording.Stream(wording.ids_in(evidence), drop_next=drop_next)
        for i in range(0, len(text), REPLAY_CHUNK):
            if t := words.feed(text[i : i + REPLAY_CHUNK]):
                yield from _shown(guard.feed(t))
        if t := words.flush():
            yield from _shown(guard.feed(t))
        yield from _shown(guard.flush())

    def _safe(text: str) -> str:
        """A text the model wrote, as it may be shown or stored: no held result in it."""
        return held_guard.fix(str(text or ""), held_names, w5)

    try:
        _gone = hidden_runs()
        _hidden: Any = _gone.mentions
    except ManifestUnreadable:
        _hidden = None

    def _vg() -> trace_view.Guard:
        """The answer's guards for what the trace box shows of a step (held, hidden, model names, row names)."""
        return trace_view.Guard(held_fix=_safe, hidden=_hidden, data=_data(), names=critique.sections(tool_texts))

    lg = tool_ctx["lang"]

    def _checks(text: str) -> list[dict[str, Any]]:
        """§6.1 in code: numbers on their objects, banned wording, band sums."""
        return (critique.check_numbers(text, tool_texts, known, lang=lg) + critique.banned(text, tool_texts, lang=lg)
                + critique.band_sums(text, bands, lang=lg, rows=tool_texts))  # fmt: skip

    def _fallback(at: str, why: str, draft_h: str, code: list[dict[str, Any]], result: list[Any]) -> Iterator[tuple[str, dict[str, Any]]]:
        """The reviewer or the revise failed: the checked draft is the answer, without the lines
        the code found wrong (their numbers are unverified)."""
        plan = critique.plan_drops(draft_h, code)
        final = plan["text"]
        tr["fallback"] = {"at": at, "reason": why, "dropped": plan["dropped"],
                          **{k: plan[k] for k in ("kept", "cut") if plan[k]}}  # fmt: skip
        view = trace_view.revise_view([], draft_h, final, code, _vg(), lg)
        yield "step", {"kind": "fallback", "at": at, "reason": why, "view": view}
        yield from _replay(final)
        result[:] = [final, plan["unverified"]]

    def _self_critique(draft: str, result: list[Any]) -> Iterator[tuple[str, dict[str, Any]]]:
        """D and E of a deep answer: the draft checked by the code and by a reviewer, then written
        again and sent. ``result`` gets [the answer, the numbers of the lines dropped]."""
        # D.1 the held guard first: neither the reviewer nor the revise sees a held result
        draft_h = _safe(draft)
        if draft_h != draft:
            tr["held_rewrite"] = True
        c0 = time.time()
        code = _checks(draft_h)  # D.2
        review: list[dict[str, Any]] | None = None
        why: str | None = None
        r_tin = r_tout = 0
        try:  # D.3 the reviewer: not streamed, JSON
            rows = "\n\n".join(tool_texts)[:REVIEW_ROWS_CHARS]
            r_msgs = [{"role": "system", "content": REVIEW.format(lang=lang)},
                      {"role": "user", "content": f"Question: {rq[:1500]}\nRound: {turn_round or '-'}\n\nTool rows:\n{rows}\n\nDraft:\n{draft_h}"}]  # fmt: skip
            r_text, r_tin, r_tout = _side(r_msgs, time.time() + REVIEW_S, REVIEW_TOKENS)
            review = critique.parse_issues(r_text, lang)
            why = None if review is not None else "unparsed"
        except TimeoutError:
            why = "timeout"
        except Exception as e:
            why = f"error: {type(e).__name__}"
        try:
            gone = hidden_runs()
            review = [i for i in review or [] if not gone.mentions(json.dumps(i, ensure_ascii=False))]
        except ManifestUnreadable:
            review = []
        issues = [_safe_obj(x, _safe) for x in critique.summary(code + review)]  # D.4
        c_ms = int((time.time() - c0) * 1000)
        steps["critique"] = {"ms": c_ms, "tokens_in": r_tin, "tokens_out": r_tout, "code": len(code),
                             "review": len(review) if why is None else None, "ok": why is None}  # fmt: skip
        nodes.append({"type": "critique", **steps["critique"]})
        # what is shown and stored names no model (Q3); the revise still reads the line as written
        seen_issues = [_safe_obj(x, lambda t: critique.unnamed(t, _data())) for x in issues]
        tr["critique"] = {"issues": seen_issues, "ok": why is None, **({"reason": why} if why else {})}
        yield "step", {"kind": "critique", "issues": seen_issues, "ms": c_ms, **({"review": False} if why else {}),
                       "view": trace_view.critique_view(seen_issues, _vg(), lg, review=why is None)}  # D.5
        if why:
            yield from _fallback("critique", why, draft_h, code, result)
            return
        if not issues:
            steps["revise"] = {"ms": 0, "tokens_in": 0, "tokens_out": 0, "changed": False}
            nodes.append({"type": "revise", **steps["revise"]})
            tr["revise"] = {"changed": False}
            yield "step", {"kind": "revise", "changed": False,
                           "view": {"lines": ["Không cần sửa." if lg == "vi" else "Nothing to fix."]}}
            yield from _replay(draft_h)
            result[:] = [draft_h, []]
            return
        # E. one streamed generation that fixes the points, through the wording and the held guard
        e0 = time.time()
        listing = "\n".join(f"- {i.get('claim') or ''} → {i.get('problem') or ''} {i.get('fix') or ''}".strip() for i in issues)
        rv_msgs = [*msgs, {"role": "assistant", "content": draft_h},
                   {"role": "user", "content": REVISE.format(issues=listing, lang=lang)}]  # fmt: skip
        out[:] = ["", [], 0, 0]
        content, e_tin, e_tout = "", 0, 0
        try:
            yield from _gen(rv_msgs, None, keep_md)
            content, _, e_tin, e_tout = out
            why = None if content.strip() and not looks_internal(content) else "empty"
        except _Leak:
            raise  # not a failed revise: the answer named a model, and the turn ends on IDENTITY
        except TimeoutError:
            why = "timeout"
        except Exception as e:
            why = f"error: {type(e).__name__}"
        tr["tokens_in"] += int(e_tin or 0)
        tr["tokens_out"] += int(e_tout or 0)
        e_ms = int((time.time() - e0) * 1000)
        steps["revise"] = {"ms": e_ms, "tokens_in": e_tin, "tokens_out": e_tout, "changed": why is None, "ok": why is None}
        if why:
            nodes.append({"type": "revise", **steps["revise"], "reason": why})
            if guard.shown:  # part of the revise was on screen: take it back
                yield from _say("retract", {"reason": "fallback"})
            guard.reset()
            yield from _fallback("revise", why, draft_h, code, result)
            return
        revised_h = _safe(_kept(content))
        if revised_h != _kept(content):
            tr["held_rewrite"] = True
        rv_issues = _checks(revised_h)
        plan = critique.plan_drops(revised_h, rv_issues)  # still wrong after the revise
        final, drop = plan["text"], plan["dropped"]
        if final != revised_h:
            yield from _say("retract", {"reason": "checks"})
            guard.reset()
            if final:
                yield from _say("token", {"text": final})
        fixed = list(dict.fromkeys(_short(str(i.get("claim") or i.get("problem") or "")) for i in seen_issues))[:8]
        steps["revise"]["dropped"] = len(drop)
        nodes.append({"type": "revise", **steps["revise"]})
        tr["revise"] = {"changed": True, "fixed": fixed, "dropped": drop, **{k: plan[k] for k in ("kept", "cut") if plan[k]},
                        **({"text": revised_h} if final != revised_h or plan["kept"] else {})}  # fmt: skip
        yield "step", {"kind": "revise", "changed": True, "fixed": fixed, "dropped": drop, "kept": plan["kept"], "cut": plan["cut"], "ms": e_ms,
                       "view": trace_view.revise_view(fixed, revised_h, final, rv_issues, _vg(), lg)}
        result[:] = [final, plan["unverified"]]

    out: list[Any] = ["", [], 0, 0]
    q_at = len(msgs) - 1  # the user's question: step A's note goes there
    a_done = [not deep]  # step A runs once, before the first generation; never for a fixed answer

    def _understand() -> Iterator[tuple[str, dict[str, Any]]]:
        a_done[0] = True
        # A. understand: one short call, not streamed; the turn goes on without it when it fails
        u0 = time.time()
        u_msgs = [{"role": "system", "content": UNDERSTAND},
                  {"role": "user", "content": f"Question: {rq[:1500]}\nRound: {turn_round or '-'}"}]  # fmt: skip
        u_why, u_tin, u_tout, got = None, 0, 0, None
        try:
            u_text, u_tin, u_tout = _side(u_msgs, time.time() + UNDERSTAND_S, UNDERSTAND_TOKENS)
            got = critique.parse_understand(u_text)
            u_why = None if got is not None else "unparsed"
        except TimeoutError:
            u_why = "timeout"
        except Exception as e:  # the draft still gets written
            u_why = f"error: {type(e).__name__}"
        understood = _understood(rq, turn_round, got, known)
        u_ms = int((time.time() - u0) * 1000)
        steps["understand"] = {"ms": u_ms, "tokens_in": u_tin, "tokens_out": u_tout, "ok": u_why is None,
                               **({"reason": u_why} if u_why else {})}  # fmt: skip
        nodes.append({"type": "understand", **steps["understand"]})
        tr["understand"] = {k: _safe_obj(v, _safe) for k, v in understood.items()}
        note = _understand_note(tr["understand"])
        if note:
            msgs[q_at]["content"] = str(msgs[q_at]["content"]) + "\n\n" + note
        planned = [registry.tool_label(n, lg) for n in prefetch]
        yield "step", {"kind": "understand", **tr["understand"], "ms": u_ms, "ok": u_why is None,
                       "view": trace_view.understand_view(tr["understand"], planned, _vg(), lg, focus=fo,
                                                          skills=[x.id for x in routed])}  # fmt: skip

    if not deep and fo.kind != "none":
        # a quick answer has no reading call (A): the object and the skills the code found are its
        # "Hiểu câu hỏi" step
        view = trace_view.understand_view({}, [registry.tool_label(n, lg) for n in prefetch], _vg(), lg, focus=fo,
                                          skills=[x.id for x in routed])  # fmt: skip
        if view:
            yield "step", {"kind": "understand", "code_only": True, "view": view}
    try:
        for rnd in range(max_rounds + 1):
            offered = registry.schemas(context.get("route"), names) if rnd < max_rounds and not answer_only else None
            g0 = time.time()
            content, tin, tout = "", 0, 0
            tcalls: list[dict[str, Any]] = []
            by_code = bool(pending_calls)
            if pending_calls:
                tcalls, pending_calls = pending_calls, []
            else:
                if not a_done[0]:
                    yield from _understand()
                    g0 = time.time()
                out[:] = ["", [], 0, 0]
                # a deep answer is a draft first: it is checked before anything is sent (C)
                yield from _gen(msgs, offered, keep_md, stream=not deep)
                content, tcalls, tin, tout = out
                if offered is None:
                    tcalls = []  # no tool is offered now: a call written as text is not run
                # DSML markup that could not be read and nothing else: the lookup made by the code
                unread = dsml_dropped[0] and not tcalls and not content.strip()
                drop = ("dsml" if unread else "internal" if looks_internal(content)
                        else "empty" if looks_empty(content) else "general" if looks_general(content) else None)  # fmt: skip
                if not tcalls and drop and not retried:
                    # the model wrote its plan instead of an answer, or nearly nothing: drop it and
                    # try once more, with the lookup made by the code (A9)
                    retried = True
                    if drop in ("empty", "general"):
                        tr[f"{drop}_retry"] = True
                    if not deep:  # a draft was never on screen
                        yield from _say("retract", {"reason": drop})
                    guard.reset()
                    nodes.append({"type": "generation", "round": rnd, "ms": int((time.time() - g0) * 1000), "tokens_in": tin,
                                  "tokens_out": tout, "content": _safe(content)[:500], "tool_calls": [], "dropped": drop})  # fmt: skip
                    tr["tokens_in"] += tin
                    tr["tokens_out"] += tout
                    # a plan to read the notes, or a method question, written as the answer: the code reads them
                    plan_notes = drop == "internal" and (registry.asks_method(rq) is not None or "method_notes" in content)
                    if (drop == "general" or plan_notes) and "method_notes" not in prefetch and registry.usable("method_notes"):
                        # about the project from memory: the code reads the notes, the model answers from them
                        msgs.append({"role": "user", "content": NO_GENERAL if drop == "general" else FORCE_ANSWER.format(lang=lang)})
                        pending_calls = [{"name": "method_notes", "arguments": {}}]
                        prefetch.append("method_notes")
                    elif tool_rounds:
                        nudge = FORCE_ANSWER.format(lang=lang) + (" " + NO_GENERAL if drop == "general" else "")
                        msgs.append({"role": "user", "content": nudge})
                    else:
                        named = next((n for n in registry.ANALYSIS_TOOLS if n in content and registry.usable(n)), None)
                        pending_calls = [{"name": named or forced or "round_report", "arguments": {}}]
                        prefetch.append(pending_calls[0]["name"])  # made by the code: allowed on any page
                    answer_only = True
                    continue
            nodes.append(
                {
                    "type": "generation", "round": rnd, "ms": int((time.time() - g0) * 1000), "tokens_in": tin,
                    "tokens_out": tout, "content": _safe(content)[:500], "tool_calls": tcalls, **({"by_code": True} if by_code else {}),
                }
            )  # fmt: skip
            tr["tokens_in"] += tin
            tr["tokens_out"] += tout
            if not tcalls or rnd == max_rounds:
                # the last round offers no tools: calls parsed from text markup are ignored too
                if content.strip():
                    answer_parts.append(_kept(content))
                break
            # a round that asks for tools: run them; any preamble text is dropped
            tool_rounds += 1
            used = list(tcalls) if by_code else tcalls[:MAX_CALLS_PER_ROUND]  # the code's own lookups are never cut
            call_at = len(msgs)
            msgs.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": c.get("name"), "arguments": c.get("arguments") or {}}}
                        for c in used
                    ],
                }
            )
            seen: set[tuple[str, str]] = set()
            fixed = ""
            for i, c in enumerate(used):
                name, args = c.get("name") or "", c.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                key = (name, json.dumps(args, sort_keys=True))
                cid = "call_%d_%d" % (rnd, i)
                step_label = registry.tool_label(name, tool_ctx["lang"])
                yield "tool_start", {"call_id": cid, "name": name, "label": step_label, "args": args}
                k0 = time.time()
                if name not in names and name not in prefetch:
                    res = fail(f"Tool '{name}' is not offered on this page.")
                elif key in seen:
                    res = fail("Duplicate call ignored.")
                else:
                    res = registry.call(name, args, tool_ctx)
                seen.add(key)
                ms = int((time.time() - k0) * 1000)
                res_round = res.get("round")
                tool_texts.append(res["model"])
                if isinstance(res.get("band_sums"), list):
                    bands.extend(res["band_sums"])
                if res_round and turn_round and res_round != turn_round:
                    other_round.append(res["model"])
                else:
                    evidence.append(res["model"])
                nodes.append(
                    {
                        "type": "tool", "call_id": cid, "name": name, "args": args, "ms": ms, "ok": res["ok"],
                        "model_text": res["model"], "ui": res["ui"], "navigate": res.get("navigate"),
                        **({"round": res_round} if res_round else {}), **({"by_code": True} if by_code else {}),
                    }
                )  # fmt: skip
                ev: dict[str, Any] = {
                    "call_id": cid, "name": name, "label": step_label, "ms": ms, "ok": res["ok"], "ui": res["ui"],
                    "model_chars": len(res["model"]), "rows": rows_of(res["model"]),
                    "gist": trace_view.tool_gist(name, res["model"], known, _vg(), lg),
                }  # fmt: skip
                if res_round:
                    ev["round"] = res_round
                if res.get("navigate"):
                    ev["navigate"] = res["navigate"]
                yield "tool_result", ev
                msgs.append({"role": "tool", "tool_name": name, "content": res["model"]})
                for src in res.get("sources") or []:
                    if isinstance(src, str) and src.strip() and src.strip() not in sources:
                        sources.append(src.strip())
                if res.get("answer"):
                    fixed = str(res["answer"])  # the tool's own answer, shown as it stands
                if (by_code and name in ("rollouts", "conditions") and res_round and str(res["model"]).startswith("MISSING |")
                        and not any(x.get("name") == "round_report" for x in used)):  # fmt: skip
                    # a round with no per-rollout rows (round 1): its report is read in the same turn,
                    # so the answer never says that round's results are missing (demo checklist 29/11)
                    used.append({"name": "round_report", "arguments": {}})
                    msgs[call_at]["tool_calls"].append({"function": {"name": "round_report", "arguments": {}}})
                    if "round_report" not in prefetch:
                        prefetch.append("round_report")
            if fixed:
                answer_parts.append(fixed)
                fixed_used = True
                yield from _shown(guard.feed(fixed) + guard.flush())
                break
            msgs[-1]["content"] += (
                f"\n[Answer the newest question now in {lang}, in the answer shape. Use only numbers shown above. "
                "Name the round once and the run next to each number. Do not call more tools unless a different lookup is clearly needed.]"
            )
        if not answer_parts and tool_rounds:
            # the model spent every round on lookups, or asked for one more on the round that
            # offers none: ask once more, as the user, for the answer from what it already has
            msgs.append({"role": "user", "content": FORCE_ANSWER.format(lang=lang)})
            if not a_done[0]:
                yield from _understand()
            g0 = time.time()
            out[:] = ["", [], 0, 0]
            yield from _gen(msgs, None, keep_md, stream=not deep)
            content, tcalls, tin, tout = out
            nodes.append({"type": "generation", "round": max_rounds + 1, "ms": int((time.time() - g0) * 1000), "tokens_in": tin,
                          "tokens_out": tout, "content": _safe(content)[:500], "tool_calls": tcalls, "forced": True})  # fmt: skip
            tr["tokens_in"] += tin
            tr["tokens_out"] += tout
            if content.strip() and not looks_internal(content) and not looks_empty(content):
                answer_parts.append(_kept(content))
    except _Leak:
        yield from _leaked()
        return
    except TimeoutError:
        # the cap cut the turn: say so, keep what was written, and record it as an error (A6)
        partial = ("".join(answer_parts) + "".join(live) + "".join(w.flush() for w in held)).strip()
        if deep:  # the draft in progress was kept unsent: it gets the wording the stream gives
            partial = _kept(partial)
        partial = held_guard.fix(partial, held_names, w5)
        if critique.model_names(partial, _data()):
            yield from _leaked()
            return
        tr["error"] = "timeout"
        tr["answer"] = partial
        yield finish("error", {"code": "timeout", "message": f"The turn cap of {int(turn_cap)} s was reached.", "partial": partial,
                               "round": turn_round or None, "fallback": None})  # fmt: skip
        return
    except Exception as e:
        tr["error"] = f"model: {e}"
        status = getattr(e, "status_code", None) or getattr(e, "code", None)
        if status in {402, 502, 503, 504} and w5 not in "".join(answer_parts):
            tables = _evidence_tables(nodes, turn_round)
            if tables:
                note = (
                    "Model tạm không khả dụng. Dưới đây là dữ liệu đã truy xuất."
                    if lg == "vi" else "The model is unavailable. Here is the retrieved data."
                )
                answer = _safe("\n\n".join([note, *tables]))
                if screen[0] or tail[0]:
                    yield from _say("retract", {"reason": "gateway"})
                tr.update(answer=answer, sources=sources, fallback={"at": "model", "status": status})
                yield "token", {"text": answer}
                yield finish("done", {
                    "turn_id": turn, "round": turn_round or None, "sources": sources,
                    "ms_total": int((time.time() - t0) * 1000),
                    "tokens_in": tr["tokens_in"], "tokens_out": tr["tokens_out"],
                })
                return
        yield finish("error", {"code": "model", "message": f"Model call failed: {e}. Slash commands still work.", "fallback": "slash"})
        return
    dropped_nums: list[str] = []
    if deep and not fixed_used and "".join(answer_parts).strip():
        # C. the draft is done; D and E check it and write the answer that is sent
        draft = "".join(answer_parts).strip()
        gens = [n for n in nodes if n.get("type") == "generation" and not n.get("by_code")]
        steps["draft"] = {"ms": sum(int(n.get("ms") or 0) for n in gens), "tokens_in": sum(int(n.get("tokens_in") or 0) for n in gens),
                          "tokens_out": sum(int(n.get("tokens_out") or 0) for n in gens)}  # fmt: skip
        n_draft = len(numbers_any(draft))
        yield "step", {"kind": "draft", "numbers": n_draft, "ms": steps["draft"]["ms"],
                       "view": trace_view.draft_view(draft, n_draft, _vg(), lg)}
        result: list[Any] = [draft, []]
        try:
            yield from _self_critique(draft, result)
        except _Leak:
            yield from _leaked()
            return
        answer_parts[:] = [result[0]]
        dropped_nums = list(result[1])
    answer = held_guard.fix("".join(answer_parts).strip(), held_names, w5)
    if not fixed_used and looks_empty(answer) and (answer or tr.get("empty_retry")):
        # nearly nothing even after the retry: one fixed line, never a stray mark on screen
        if screen[0] or tail[0]:
            yield from _say("retract", {"reason": "empty"})
        answer = EMPTY_ANSWER[0 if lang == "Vietnamese" else 1]
        tr["empty_answer"] = "fixed"
        yield from _say("token", {"text": answer})
    elif not fixed_used and looks_general(answer):
        # still "from general knowledge" after the retry: those sentences go, the rest stands
        if screen[0] or tail[0]:
            yield from _say("retract", {"reason": "general"})
        kept = drop_general(answer)
        answer = EMPTY_ANSWER[0 if lang == "Vietnamese" else 1] if looks_empty(kept) else kept
        tr["general_dropped"] = True
        yield from _say("token", {"text": answer})
    if critique.model_names(answer, _data()) or critique.model_names(screen[0] + tail[0], _data()):
        yield from _leaked()  # the last word of the stream, or a name the deep checks left
        return
    if tail[0]:  # the last word kept back is no name: it goes out now
        screen[0] += tail[0]
        yield "token", {"text": tail[0]}
        tail[0] = ""
    if answer != "".join(answer_parts).strip() and not tr.get("empty_answer") and not tr.get("general_dropped"):
        tr["held_rewrite"] = True  # a line gave a held run a result: the W5 sentence stands there
    tr["answer"] = answer
    asked = question if rq == question else f"{question}\n{rq}"  # a follow-up's numbers come from both

    def _grounded(text: str) -> tuple[list[dict[str, Any]], list[str]]:
        """The numbers of ``text`` and the ones left unverified (``ground``; with no lookup, a
        number the question does not have)."""
        nums = ground(text, evidence, asked)
        if not tool_rounds and nums:
            return nums, [n["text"] for n in nums if n["text"] not in question and not n.get("label")]
        return nums, [n["text"] for n in nums if not n["grounded"]]

    def _on_object(text: str) -> tuple[list[dict[str, Any]], list[str]]:
        """§6.1 numbers on the wrong object, and their numbers."""
        found = critique.check_numbers(text, tool_texts, known, lang=lg)
        return found, list(dict.fromkeys(str(i["number"]) for i in found))

    def _missing(text: str, nums: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The unverified numbers of ``text`` (``nums``) that no tool row of the turn gives,
        another round's rows included: the only ones the fix pass rewrites or drops. A number
        only another round's rows give (or derive) stays as it is, listed and marked
        ``round_mismatch`` (live 1/12/2026: C_70's 50/60 of tray-r1, asked with tray-jig-r1 in
        the top bar)."""
        there = {n["text"] for n in ground(text, other_round) if n["grounded"]} if other_round else set()
        return [n for n in nums if not n["grounded"] and n["text"] not in there]

    def _fix_numbers(text: str, nums: list[dict[str, Any]], found: list[dict[str, Any]], before: list[str],
                     res: list[str]) -> Iterator[tuple[str, dict[str, Any]]]:  # fmt: skip
        """The correction pass of a quick answer (Hiếu, 1/12/2026): one more generation with the
        same rows rewrites the sentences that hold an unverified number, writing only those (JSON,
        ``apply_fixes`` puts them in place); a sentence still unverified after it goes, the lines
        and tables keep their shape. The draft stays on
        screen until the pass is done, then it is taken back and the corrected answer sent;
        ``res`` gets the answer."""
        f0 = time.time()
        listing = "\n".join([f"- {t}: not in the rows" for t in dict.fromkeys(n["text"] for n in _missing(text, nums))]
                            + [f"- {i['number']}: {i['problem']} {i['fix']}" for i in found])  # fmt: skip
        # the same messages as the answer (every tool row: a fix may need a row the number's
        # neighbours are not in), then the answer and the short instruction; the reply is JSON
        fx_msgs = [*msgs, {"role": "assistant", "content": text},
                   {"role": "user", "content": FIX_NUMBERS.format(nums=listing, lang=lang)}]  # fmt: skip
        why: str | None = None
        content, f_tin, f_tout, applied = "", 0, 0, 0
        fixed = text
        try:
            content, f_tin, f_tout = _side(fx_msgs, time.time() + FIX_S, FIX_TOKENS)
            fixes = critique.parse_fixes(content)
            if fixes is None:
                why = "unparsed"
            else:
                spliced, applied = apply_fixes(text, [(o, _safe(n)) for o, n in fixes], before)
                fixed = _safe(_kept(spliced)) if applied else text
                why = "general" if looks_general(fixed) else None
                fixed = text if why else fixed
        except TimeoutError:
            why = "timeout"
        except Exception as e:  # the draft is checked by code alone
            why = f"error: {type(e).__name__}"
        nodes.append({"type": "generation", "pass": "fix_numbers", "ms": int((time.time() - f0) * 1000), "tokens_in": f_tin,
                      "tokens_out": f_tout, "content": _safe(content)[:500], "tool_calls": [], "fixes": applied,
                      **({"reason": why} if why else {})})  # fmt: skip
        if critique.model_names(fixed, _data()):
            raise _Leak
        nums2 = _grounded(fixed)[0]
        found2, wrong2 = _on_object(fixed)
        missing2 = _missing(fixed, nums2)
        after = list(dict.fromkeys([n["text"] for n in missing2] + wrong2))
        final, gone = fixed, 0
        if after:  # still unverified: the sentences that hold them go
            on_lines: dict[str, set[str]] = {}
            for i in found2:
                on_lines.setdefault(str(i["line"]), set()).add(str(i["number"]))
            bad = {n["text"] for n in missing2 if "chart" not in n}
            charts_bad = {int(n["chart"]) for n in missing2 if "chart" in n}
            final, gone = drop_numbers(fixed, bad, on_lines, charts_bad)
            if looks_empty(final):
                final = EMPTY_ANSWER[0 if lang == "Vietnamese" else 1]
        tr["fix_unverified"] = {"before": before, "after": after, "dropped_sentences": gone, **({"reason": why} if why else {})}
        yield "step", {"kind": "fix", "view": trace_view.fix_view(before, after, gone, why, _vg(), lg)}
        if final != text:
            yield from _say("retract", {"reason": "fix_numbers"})
            guard.reset()
            yield from _replay(final)
            if critique.model_names(screen[0] + tail[0], _data()):
                raise _Leak
            if tail[0]:
                screen[0] += tail[0]
                yield "token", {"text": tail[0]}
                tail[0] = ""
        res[:] = [final]

    numbers, unverified = _grounded(answer)
    unverified += [t for t in dropped_nums if t not in unverified]
    if steps:
        tr["steps"] = steps
    if not deep and answer:
        # §6.1 on a quick answer: a number unverified or on the wrong object gets one correction
        # pass (Hiếu, 1/12/2026); the other findings are recorded and the text keeps them
        num_issues, wrong = _on_object(answer)
        unverified += [t for t in wrong if t not in unverified]
        # never on a turn about a held run (asked or answered), nor on a fixed answer: a second
        # generation gets no chance to write a held result
        fixable = (tool_rounds and tool_texts and not fixed_used and not tr.get("empty_answer") and answer not in EMPTY_ANSWER
                   and w5 not in answer and not tr.get("held_rewrite") and not tr.get("held_retract")
                   and not held_guard.named(f"{rq}\n{answer}", held_names))  # fmt: skip
        target = list(dict.fromkeys([n["text"] for n in _missing(answer, numbers)] + wrong))
        if target and fixable:
            fixed_answer = [answer]
            try:
                yield from _fix_numbers(answer, numbers, num_issues, target, fixed_answer)
            except _Leak:
                yield from _leaked()
                return
            if fixed_answer[0] != answer:
                answer = tr["answer"] = fixed_answer[0]
                numbers, unverified = _grounded(answer)
                num_issues, wrong = _on_object(answer)
                unverified += [t for t in wrong if t not in unverified]
        others = critique.banned(answer, tool_texts, lang=lg) + critique.band_sums(answer, bands, lang=lg, rows=tool_texts)
        if num_issues or others:
            tr["code_checks"] = [_safe_obj(_issue_record(i), _safe) for i in num_issues + others]
        view = trace_view.checks_view(numbers, unverified, num_issues + others, _vg(), lg)
        yield "step", {"kind": "checks", "issues": len(num_issues) + len(others), "view": view}
    # A distance claim can be contradicted even though all its literals occur in the evidence.
    if answer and not fixed_used:
        distance_issues = critique.scoped_distance_all(answer, evidence, lang=lg)
        if distance_issues:
            claims = {str(i["claim"]) for i in distance_issues}
            kept, dropped = drop_sentences(answer, lambda sentence, _: any(c in sentence for c in claims))
            if dropped:
                answer = kept if not looks_empty(kept) else EMPTY_ANSWER[0 if lg == "vi" else 1]
                tr["answer"] = answer
                tr["distance_claims_dropped"] = dropped
                numbers, unverified = _grounded(answer)
                unverified += [t for t in dropped_nums if t not in unverified]
                yield from _say("retract", {"reason": "checks"})
                yield "token", {"text": answer}
    # a number found only in a result of another round: not checked against this round
    elsewhere = [n["text"] for n in ground(answer, other_round) if n["grounded"]] if other_round else []
    mismatch = [t for t in unverified if t in elsewhere]
    tr["numbers"] = numbers
    tr["unverified"] = unverified
    tr["sources"] = sources
    if mismatch:
        tr["round_mismatch"] = mismatch
    if not answer:
        tr["error"] = "empty answer"
    yield finish("done", {"turn_id": turn, "ms_total": int((time.time() - t0) * 1000), "tokens_in": tr["tokens_in"], "tokens_out": tr["tokens_out"],
                          "numbers": numbers, "unverified": unverified, "round": turn_round or None, "round_mismatch": mismatch,
                          "sources": sources, "no_narration": (not answer) or None, "focus": fo.row()})  # fmt: skip


def sse(event: str, data: dict[str, Any]) -> bytes:
    return (f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n").encode()


def stream(body: dict[str, Any]) -> Iterator[bytes]:
    """SSE bytes of a turn, for ``POST /api/chat``."""
    for ev, data in events(body):
        yield sse(ev, data)
