# ruff: noqa: E501, UP031  (ported prompt, guard-regex and tool-schema strings stay on one line)
"""Tool registry of the chat: schemas, which tools a page and a question offer, and ``call``."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .common import HOSTED, Result, catalog, fail, norm
from .resolve import resolve_dataset
from .tools_data import (
    catalog_search,
    dataset_stats,
    episode_get,
    episode_list,
    lineage,
    qa_summary,
)
from .tools_methods import has_note, method_notes
from .tools_objects import benchmark, conditions, rollout_get, rollouts, run_card, train_log
from .tools_ops import KINDS, findings, job_get, job_list, open_page, propose_job
from .tools_project import (
    colab_sessions,
    compare_runs_60,
    failure_table,
    project_status,
    train_progress,
)
from .tools_round import (
    RANK_RX,
    asks_held,
    asks_hidden,
    ego_summary,
    names_planned,
    pair_comparisons,
    pair_runs_named,
    round_diagnosis,
    round_report,
    rounds_named,
    rounds_side_by_side,
    runs_named,
    strip_round_refs,
)
from .tools_runs import (
    eval_failures,
    eval_summary,
    ledger_query,
    log_tail,
    loop_proposals,
    run_compare,
    run_list,
    run_metrics,
)

ToolFn = Callable[[dict[str, Any], dict[str, Any]], Result]
MAX_OFFERED = 7  # plus open_page
ANALYSIS_TOOLS = ["round_report", "round_diagnosis", "pair_comparisons"]
# what a deep analysis may read in a row: the round's facts first, then failures, training,
# other rounds side by side and the project's next steps (Hiếu, 28/11/2026)
DEEP_TOOLS = [*ANALYSIS_TOOLS, "failure_table", "train_progress", "rounds_side_by_side", "project_status",
              "rollouts", "conditions", "train_log", "run_card", "benchmark", "rollout_get"]  # fmt: skip

# The step names the reasoning trace shows (vi, en); web/chat.js TOOL_LABELS holds the same pairs
TOOL_LABELS: dict[str, tuple[str, str]] = {
    "round_report": ("Báo cáo vòng", "Round report"),
    "round_diagnosis": ("Chẩn đoán vòng", "Round diagnosis"),
    "rounds_side_by_side": ("Các vòng cạnh nhau", "Rounds side by side"),
    "pair_comparisons": ("Phép so sánh cặp", "Paired comparisons"),
    "failure_table": ("Bảng lỗi", "Failure table"),
    "train_progress": ("Tiến độ train", "Training progress"),
    "project_status": ("Diễn tiến dự án", "Project status"),
    "compare_runs_60": ("So sánh 60 lượt", "60 rollouts compared"),
    "method_notes": ("Cách làm", "Method notes"),
    "colab_sessions": ("Phiên Colab", "Colab sessions"),
    "rollouts": ("Các lượt thi", "Rollouts"),
    "rollout_get": ("Chi tiết một lượt thi", "One rollout"),
    "conditions": ("Các điều kiện thi", "Conditions"),
    "train_log": ("Log training", "Training log"),
    "benchmark": ("Kết quả chuẩn", "Benchmarks"),
    "run_card": ("Toàn bộ chuỗi của run", "Run end to end"),
    "ego_summary": ("Video egocentric", "Egocentric video"),
    "catalog_search": ("Tìm bộ dữ liệu", "Dataset search"),
    "dataset_stats": ("Thống kê bộ dữ liệu", "Dataset statistics"),
    "episode_list": ("Danh sách episode", "Episode list"),
    "episode_get": ("Chi tiết episode", "Episode details"),
    "qa_summary": ("Kết quả QA", "QA summary"),
    "run_list": ("Danh sách run", "Run list"),
    "run_metrics": ("Đường loss của run", "Run curve"),
    "run_compare": ("So đường của các run", "Run curves compared"),
    "log_tail": ("Log", "Log"),
    "eval_summary": ("Kết quả thi trước", "Earlier eval"),
    "eval_failures": ("Lỗi khi thi", "Eval failures"),
    "loop_proposals": ("Đề xuất của vòng lặp", "Loop proposals"),
    "ledger_query": ("Sổ chi phí", "Cost ledger"),
    "job_list": ("Danh sách job", "Job list"),
    "job_get": ("Chi tiết job", "Job details"),
    "findings": ("Phát hiện QA", "QA findings"),
    "lineage": ("Nguồn gốc dữ liệu", "Data lineage"),
    "open_page": ("Mở trang", "Open page"),
    "propose_job": ("Đề xuất job", "Job proposal"),
}


def tool_label(name: str, lang: str = "vi") -> str:
    """The readable name of a tool for the trace; the raw name when none is set."""
    pair = TOOL_LABELS.get(name)
    return (pair[1] if lang == "en" else pair[0]) if pair else name


# Tools a hosted model never gets: they read jobs, logs, findings and the egocentric pipeline,
# which name the team's own videos (internal data), and they have no public-only filter
# (CLAUDE.md: internal data never goes to a hosted API)
LOCAL_ONLY = frozenset({"ego_summary", "findings", "job_get", "job_list", "log_tail"})


def usable(name: str) -> bool:
    """False for a local-only tool while a hosted model answers the turn."""
    return not (HOSTED.get() and name in LOCAL_ONLY)


def P(**props: tuple[str, str]) -> dict[str, Any]:
    """JSON-schema helper: ``P(name=('string', 'desc'), ...)``; names ending in ``_REQ`` are required."""
    properties: dict[str, Any] = {}
    required: list[str] = []
    for k, (t, d) in props.items():
        if k.endswith("_REQ"):
            k = k[:-4]
            required.append(k)
        properties[k] = {"type": t, "description": d}
    return {"type": "object", "properties": properties, "required": required}


TOOLS: dict[str, tuple[ToolFn, str, str, dict[str, Any]]] = {
    "ego_summary": (ego_summary, "/ego", "The egocentric (human first-person video) pipeline in numbers: clips in, episodes exported, clips rejected by QA or left out, the QA reasons. Call this for any question about egocentric or human video clips as a whole (video người, clip egocentric, đã xuất, bị loại).", P()),
    "round_report": (round_report, "/round", "ALL facts of the selected task and ONE Failure -> Data round in one call, as labelled data rows in the user's language, tagged with the round they belong to: each model's test result with its confidence interval and the reading rules (marks met or not), the model with the most successes and whether the intervals tell the models apart, where the robot fails, the side-by-side table against earlier runs, the diagnosis summary, the data order, the cost of the round, the limits, the points worth raising and options for next steps. Also the status of a task that has no round yet. Call this FIRST for results, status, 'which model has the most successes', 'does it meet the mark', 'where does it fail', 'cost of the round', 'analyse', 'comment', 'assess', 'why', 'what next', 'summarise' (kết quả, đạt mốc, hỏng ở đâu, chi phí vòng, nhận xét, phân tích, đánh giá, vì sao, nên làm gì, tóm tắt).",
                     P()),
    "round_diagnosis": (round_diagnosis, "/diagnosis", "Diagnosis of the selected round: each failure group (c1-c8) with its diagnosis and whether it got data, the step-4 system checks (H1-H3) with their verdict and ticket, and the cost of generating and checking the data. Call this for 'why were these groups chosen', 'which system issues were ruled out', 'what did step 4 find', tickets (vì sao chọn cụm, lỗi hệ thống nào đã loại trừ, bước 4, phiếu).",
                        P()),
    "rounds_side_by_side": (rounds_side_by_side, "/round", "Two or more rounds the question names, each with its own facts under its own title, placed side by side (different scene, eval set and scorer: never compared as a result). Call this when the question names two rounds (vòng 1 và vòng đồ gá, both rounds).",
                            P(rounds=("array", "round ids, e.g. tray-r1, tray-jig-r1"))),
    "pair_comparisons": (pair_comparisons, "/comparisons", "The paired comparisons fixed in advance between the models of the DA-34 round, each with its difference, confidence interval and McNemar p, read descriptively. Call this for confidence intervals, significance, 'is the difference real' (khoảng tin cậy, phép so sánh, có khác biệt thật không).",
                         P()),
    "failure_table": (failure_table, "/failures", "Failure labels by run for every round of the task (or the round the question names): one row per failure label with the count of each run, then failed and n per run, the scorer version of each round and whether two rounds can be compared. Never a run whose result is not presented. Call this for every failure type, failure statistics, a table of failures (thống kê lỗi, toàn bộ loại lỗi, bảng lỗi, nhãn lỗi, lỗi theo run).",
                      P(round=("string", "round id, e.g. tray-r1 or tray-jig-r1; omit for every round"))),
    "compare_runs_60": (compare_runs_60, "/compare60", "Run M (repeat 0, 60 rollouts) set beside the runs of round 1 (C_ALL, C_70, B_ALL, B_70) on one 60-rollout ladder: success, success when the placing threshold is relaxed to 5, 7.5, 10, 15 and 20 cm, rollouts that reached table B, and the placement spread (distance and yaw p50/p90, yaw within 10 degrees), each as count/60 (percent); the scene and scorer of each run, the repeats range of M and the counting rule. Side by side only. Call this to compare M with C_70 or the other runs, for thresholds (≤ 5 / 7,5 / 10 cm, nới ngưỡng), reaching table B (tới bàn B) or placement deviation (độ lệch).",
                        P()),
    "train_progress": (train_progress, "/train", "Training progress of each run of the round(s): steps done of max, state, steps per second, VM hours by phase (setup, train, persist) and whether they cover the whole run, measured training CU, and the loss as a trend only (first value, end mean, late trend) with the note that training loss is not a measure of the result. Call this for training progress, phases, training logs, loss of a run (tiến độ train, các phase, log training, loss, train mất bao lâu).",
                       P(round=("string", "round id; omit for every round"))),
    "project_status": (project_status, "/status", "Where the project stands: the latest presented result with its numbers, the dated timeline of work since 18/11 with results, the next steps written in the docs, and how the rounds of the task link (default round, previous and next round). Says which parts the index does not have yet. Call this for project status, progress so far, what has been done, what is the latest result, what comes next (tình hình dự án, diễn tiến, đã làm gì, kết quả mới nhất, bước tiếp theo).",
                       P()),
    "colab_sessions": (colab_sessions, "/sessions", "The Colab sessions of the index: each with its GPU, state (stopped, stale, running) and last heartbeat, whether any runs, and when the index was built. Call this for 'is a job or Colab session running', 'which GPU', 'phiên Colab nào đang chạy'.",
                       P()),
    "rollouts": (rollouts, "/rollouts", "Every rollout of the jig round (run M, 180 rollouts), filtered by run, level, seed, repeat, failure label or success and sorted by distance, yaw or simulated time: up to 30 rows, each naming its run, level, seed, repeat, failure, distance to target (cm), yaw (deg), simulated time (s), the first failed step and a link to its follow page; then statistics the code computed on the whole filtered set: counts, distance bands (≤ 5 / 5–7,5 / 7,5–10 / > 10 cm, adding up to n), the first failed step by failure and level, simulated time of successes and failures (mean, median), distance and yaw p50/p90. Call this for 'which rollout', 'farthest', 'how many rollouts between 5 and 7,5 cm', 'how long did failures take', 'at which step did the tilt happen' (lượt nào, xa nhất, từng lượt, bao nhiêu lượt lệch 5–7,5 cm, thời gian mô phỏng, hỏng ở bước nào).",
                 P(run=("string", "run id, e.g. M"), level=("integer", "1 or 2"), seed=("integer", "condition seed, e.g. 1000107"), repeat=("integer", "0, 1 or 2"),
                   failure=("string", "failure label, e.g. L-PLACE-POSE, L-TRAY-TILT"), success=("boolean", "true for successes, false for failures"),
                   sort=("string", "dist_cm | yaw_deg | sim_s"), order=("string", "desc (default) | asc"), limit=("integer", "max rows, ≤ 30"))),
    "rollout_get": (rollout_get, "/rollout", "ONE rollout of the jig round by ep (e.g. M/l2-s1000107-r1) or run, level, seed and repeat: the time each step latched, the step it failed at, distance, yaw, tray height and its follow link.",
                    P(ep=("string", "rollout id, e.g. M/l2-s1000107-r1"), run=("string", "run id"), level=("integer", "level"), seed=("integer", "seed"), repeat=("integer", "0, 1 or 2"))),
    "conditions": (conditions, "/conditions", "The conditions (seeds) of the jig round, hardest first: successes out of the three repeats, the main failure, mean distance and yaw, the follow link; then the spread of successes by level (all three, two, one, none), checked against the round's repeat table. Call this for 'which seeds or conditions', 'failed all three repeats', 'where do the failures concentrate' (seed nào, điều kiện nào, cả 3 lượt, tập trung ở đâu).",
                   P(run=("string", "run id"), level=("integer", "1 or 2"), failure=("string", "a failure label any repeat had"), passed=("integer", "successes out of the repeats, 0 to 3"), limit=("integer", "max rows, ≤ 60"))),
    "train_log": (train_log, "/trainlog", "The training log of ONE run: the loss sampled to at most 20 points (step, value) and the validation loss, the first step from which the loss stays flat (with its rule), the eval/err metrics at the end of the W&B log as name and value, the end of the progress bar (steps, elapsed, it/s, exit code), speed, VM phases and GPU, and a line chart of those points. The loss and the eval/err in the log never measure the test result. Call this to read a training log, eval/err metrics, when the loss went flat, plateaus (đọc log training, eval/err, loss đi ngang từ bước nào).",
                  P(run=("string", "run id, e.g. M or C_70"))),
    "benchmark": (benchmark, "/benchmark", "The reference results in the index: the authors' Ψ₀ checkpoint on the two-table task (successes/n, level, simulator, source file), the earlier eval of policy C before round 1 by level, and one summary row of run M beside round 1 on 60 rollouts. A paper figure only when the index has one; otherwise missing=paper. Call this for benchmark, the authors' checkpoint, Ψ₀/psi0, the two-table task, the paper (benchmark, checkpoint của tác giả, hai bàn, paper).",
                  P()),
    "run_card": (run_card, "/runcard", "ONE run end to end: its train set (the parts really used by kind and story, beside the batch each came from, and the card's QA), its training (steps, GPU, loss trend), its test result (headline, by level, the place step), its failures, cost and sources. Never the test result of a run that is not presented. Call this for a run end to end, 'the whole chain of run M', 'walk me through' (toàn bộ chuỗi, từ đầu đến cuối, end to end).",
                 P(run=("string", "run id, e.g. M"))),
    "catalog_search": (catalog_search, "/catalog", "List datasets in the catalog. Use for 'what datasets', 'which sets are teleop/egocentric/synthetic', find a dataset by text.",
                       P(q=("string", "free text"), data_type=("string", "egocentric | teleop | synthetic"), task=("string", "tray | two_table"), status=("string", "current | upstream"), limit=("integer", "max rows"))),
    "dataset_stats": (dataset_stats, "/stats", "Statistics of ONE dataset: episodes, hours, frames, fps, size, length histogram.",
                      P(dataset_id_REQ=("string", "dataset id or alias such as S70, S1, ALL, psi-two-table"))),
    "episode_list": (episode_list, "/eps", "List episodes of a dataset, filterable by QA status (pass|flag|reject) or reason, sortable (-s = longest first).",
                     P(dataset_id_REQ=("string", "dataset id"), qa=("string", "pass | flag | reject"), reason=("string", "QA reason text"), sort=("string", "field name, prefix - for descending"), limit=("integer", "max rows"))),
    "episode_get": (episode_get, "/ep", "Details of ONE episode: QA checks with value vs threshold, length, level, outcome.",
                    P(dataset_id_REQ=("string", "dataset id"), episode_id_REQ=("string", "episode index like 278 or id ep_..."))),
    "qa_summary": (qa_summary, "/qa", "QA result of a dataset: pass/flag/reject counts and the reasons (or failure reasons for simulator data).",
                   P(dataset_id_REQ=("string", "dataset id or work id"))),
    "run_list": (run_list, "/runs", "List training runs with step, loss and state.", P(state=("string", "running | stopped"))),
    "run_metrics": (run_metrics, "/metrics", "Training curve of ONE run (loss by default): first, last, min.",
                    P(run_id_REQ=("string", "run id or branch like B_70, C_70, C_ALL"), keys=("string", "metric names, comma separated"), from_step=("integer", "start step"), points=("integer", "points to plot"))),
    "run_compare": (run_compare, "/compare", "Overlay the curves of 2 to 4 runs and diff their config.",
                    P(run_ids_REQ=("array", "2 to 4 run ids or branches"), metric=("string", "default loss"))),
    "log_tail": (log_tail, "/log", "Last lines of a job log or a training run log, optional grep.",
                 P(job_id_REQ=("string", "job id j-... or run id"), n=("integer", "lines"), grep=("string", "filter text"))),
    "eval_summary": (eval_summary, "/eval", "The EARLIER evaluation of policy C (before the round, per level): success per level, pass rate per stage, failure labels. Use only when the user names policy C or a level.",
                     P(eval_id=("string", "C"))),
    "eval_failures": (eval_failures, "/fails", "Failures of the evaluation by label (L-PLACE-POSE ...), placement error in cm.",
                      P(eval_id=("string", "C"), label=("string", "failure label"), limit=("integer", "max rows"))),
    "loop_proposals": (loop_proposals, "/loop", "Failure clusters, diagnosis and data budget of the flywheel loop.", P(eval_id=("string", "C"))),
    "ledger_query": (ledger_query, "/ledger", "Cost ledger: estimated and measured kept as separate rows.",
                     P(group_by=("string", "story | host | kind"), measure_kind=("string", "estimated | measured"), since=("string", "ISO date or run prefix"))),
    "job_list": (job_list, "/jobs", "List console jobs (ingest, deid, qa, agentqa ...) with state and duration.", P(state=("string", "ok | failed | running | queued | cancelled"), kind=("string", "kind text"), limit=("integer", "max rows"))),
    "job_get": (job_get, "/job", "Details of ONE job: state, argv, duration, last log lines.", P(job_id_REQ=("string", "job id j-..."))),
    "findings": (findings, "/findings", "Agent QA and rule-layer findings with status. source rule|llm.",
                 P(input=("string", "filter text"), source=("string", "rule | llm"), status=("string", "open | accepted | rejected | flag"))),
    "lineage": (lineage, "/lineage", "Where a dataset comes from and what is built from it.",
                P(dataset_id_REQ=("string", "dataset id"), direction=("string", "up | down | both"))),
    "method_notes": (method_notes, "/method", "How the work is done, checked against the project's docs: methods, definitions, procedures and recipes, each fact with its doc. Topics: the Failure -> Data steps, step-4 system checks, HE-1, the eval procedure and success rule, scorer version 1 vs 2, confidence intervals and reading rules, randomisation levels 0/1/2, the jig2 scene, the Ψ0 architecture, run M's training recipe (learning rate, batch, steps), data types, synthetic S1/S2 and the planner, the 6-tier pipeline, LeRobot formats, de-identification, data QA checks, Agent QA/QC and injected defects, the simulator, robot G1 and teleop, holdout and the gate, the two tasks, the console pages, team roles. Call this for 'what is', 'how does ... work', 'how is ... computed', 'what is the difference between', architecture, recipe (là gì, nghĩa là gì, hoạt động thế nào, cách tính, khác nhau thế nào, quy trình, kiến trúc, công thức). Not for results: results come from round_report.",
                     P(topic=("string", "optional: a topic id or words, e.g. levels, scorer-versions, psi0, run-m-recipe, deid"))),
    "open_page": (open_page, "/open", "Navigate the console to a page: home, data, data/<id>, jobs, runs, eval, loop, qa.",
                  P(route_REQ=("string", "e.g. data/S70, runs, eval, #/jobs"))),
    "propose_job": (propose_job, "/run", "Propose a job (ingest, deid, pose, annotate, qa, report, pipeline, human1m, export.zip, agentqa.run). Starts nothing, shows a confirm card. Never training.",
                    P(kind_REQ=("string", "one of: " + ", ".join(KINDS)), params=("object", "e.g. {\"work\": \"src_158ec3c8\"} or {\"input\": \"fwdata/...\"}"))),
}  # fmt: skip

PAGE_TOOLS: dict[str, list[str]] = {
    "data": [
        "catalog_search",
        "dataset_stats",
        "episode_list",
        "episode_get",
        "qa_summary",
        "lineage",
    ],
    "runs": ["run_list", "run_metrics", "train_log", "run_compare", "ledger_query"],
    "eval": ["rollouts", "conditions", "rollout_get", "eval_summary", "eval_failures", "loop_proposals", "run_list"],
    "sim": ["rollouts", "conditions", "rollout_get", "run_list"],
    "follow": ["rollouts", "conditions", "rollout_get", "run_list"],
    "tasks": ["benchmark", "run_list", "eval_summary"],
    "loop": ["eval_summary", "eval_failures", "loop_proposals", "run_list"],
    "jobs": ["colab_sessions", "job_list", "job_get", "log_tail", "propose_job", "qa_summary"],
    "qa": ["findings", "job_get", "log_tail", "propose_job"],
    "home": ["catalog_search", "run_list", "eval_summary", "job_list", "findings", "ledger_query"],
}


ROUND_PAGES = {"home", "tasks", "report", "follow", "base", "design", "loop", "diagnose", "eval", "cost"}


def page_of(route: Any) -> str:
    r = str(route or "").lstrip("#").lstrip("/")
    return r.split("?", 1)[0].split("/", 1)[0] or "home"


# offered on every page, after the page's own tools: what a method or a term means is asked anywhere
EVERY_PAGE = ["method_notes"]


def tool_names_for(route: Any) -> list[str]:
    return list(PAGE_TOOLS.get(page_of(route), PAGE_TOOLS["home"])) + EVERY_PAGE + ["open_page"]


def describe(route: Any = None) -> list[dict[str, Any]]:
    names = tool_names_for(route) if route is not None else list(TOOLS)
    return [
        {"name": n, "description": TOOLS[n][2], "parameters": TOOLS[n][3], "slash": TOOLS[n][1]}
        for n in names
    ]


def schemas(route: Any, names: list[str] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": n, "description": TOOLS[n][2], "parameters": TOOLS[n][3]},
        }
        for n in (names or tool_names_for(route))
    ]


_RUN_RX = re.compile(
    r"\b(B_70|C_70|C_ALL)\b|\b(loss|run|runs|train|training|checkpoint|step|steps)\b|huấn luyện",
    re.I,
)
_EVAL_RX = re.compile(
    r"\b(eval|evaluation|success|failure|failures|policy)\b|thành công|hỏng|bước nào|đánh giá|lỗi eval",
    re.I,
)
_JOB_RX = re.compile(r"\b(job|jobs|log|logs|pipeline|duration)\b|chạy mất|việc", re.I)
_COST_RX = re.compile(r"\b(cost|ledger|CU|budget)\b|chi phí|ngân sách", re.I)
_LOOP_RX = re.compile(r"\b(loop|cluster)\b|sinh thêm|cụm|vòng lặp", re.I)
_ANALYSE_RX = re.compile(
    r"\b(analy[sz]e|analysis|comment|assess|review|why|summar\w+|conclusion|what next|next step|improve|insight|recommend\w*)\b|"
    r"nhận xét|phân tích|đánh giá|vì sao|tại sao|nên làm|làm gì tiếp|tóm tắt|kết luận|cải thiện|bài học|có tốt|ổn không|"
    r"\bround\b|vòng 1|vòng này|của vòng|kết quả|tốt nhất|\bbest\b|hỏng ở|hỏng nhiều|fails? (at|where|most)|where does .* fail|điểm mạnh|điểm yếu|task này|this task|"
    r"đang ở đâu|còn thiếu|thiếu gì|tình hình|tiến độ|where does it stand|\bstatus\b|what is missing|\btốn\b|bao nhiêu tiền|"
    r"so sánh|khác nhau|bước nào|từng bước|bài mẫu|dữ liệu|kiểm định|lỗi cấy|chẩn đoán|nhóm lỗi|cụm lỗi|"
    r"\bcompare|which step|each step|demonstration|planted|diagnos|failure group",
    re.I,
)
_EGO_RX = re.compile(r"egocentric|\bego\b|video người|human video|first-person|góc nhìn người", re.I)
_QA_RX = re.compile(r"\bQA\b|flag|reject|\bfindings?\b|phát hiện", re.I)

# Which page group a question topic belongs to (the page whose tool set it pulls in).
TOPIC_PAGE = {
    "data": "data",
    "qa": "qa",
    "runs": "runs",
    "eval": "eval",
    "loop": "loop",
    "jobs": "jobs",
    "cost": "runs",
}


def _dataset_in(q: str) -> list[str]:
    """Dataset ids or aliases written in the question: an id-looking token, or a short src hash."""
    ids: dict[str, str] = {}
    for r in catalog().get("rows", []):
        ids[norm(r["id"])] = r["id"]
        for a in r.get("aliases") or []:
            ids[norm(a)] = r["id"]
    hit: list[str] = []
    for tok in re.findall(r"[A-Za-z0-9_+\-]+", q):
        looks = bool(re.search(r"[0-9_\-]", tok)) or (tok.isupper() and len(tok) >= 3)
        if looks and norm(tok) in ids:
            hit.append(ids[norm(tok)])
        elif re.fullmatch(r"[0-9a-f]{8}", tok.lower()) and resolve_dataset(tok)[0] == "ok":
            hit.append(tok)
    return hit


def topics_of(question: Any) -> dict[str, list[str]]:
    """Topics a question's words point at, in detection order, each with its tools in priority."""
    q = str(question or "")
    out: dict[str, list[str]] = {}
    if _dataset_in(q):
        out["data"] = ["dataset_stats", "qa_summary", "episode_list"]
    elif _QA_RX.search(q):
        out["qa"] = ["qa_summary", "findings"]
    if _RUN_RX.search(q):
        out["runs"] = ["run_list", "run_compare", "run_metrics"]
    if _EVAL_RX.search(q):
        out["eval"] = ["eval_summary", "eval_failures"]
    if _LOOP_RX.search(q):
        out["loop"] = ["loop_proposals"]
    if _JOB_RX.search(q):
        out["jobs"] = ["job_list", "log_tail", "job_get"]
    if _COST_RX.search(q):
        out["cost"] = ["ledger_query"]
    return out


def intent_tools(question: Any) -> list[str]:
    """Deterministic prefilter: tools a question's words point at. Two topics are interleaved."""
    per = list(topics_of(question).values())
    names: list[str] = []
    for i in range(max((len(p) for p in per), default=0)):
        names += [p[i] for p in per if i < len(p)]
    return list(dict.fromkeys(names))


_SPECIFIC_RX = re.compile(
    r"\b(src_|ep_|egx_|j-)\w+|\b[A-Z][A-Za-z]*_?\d\w*\b|\b(B_70|C_70|C_ALL|B_ALL)\b|policy C|eval C|\bQA\b|\bloss\b|"
    r"\bjobs?\b|\bruns?\b|dataset|\btập\b|liệt kê|\blist\b|story|ledger|sổ",
    re.I,
)
_COUNT_RX = re.compile(r"bao nhiêu|how many|đã xuất|export|bị loại|reject|tổng|total|tóm tắt|summar", re.I)


def _specific(q: str) -> bool:
    """The question names one dataset, run, job or policy, or asks for a list: a lookup, not a reading."""
    return bool(_dataset_in(q)) or bool(_SPECIFIC_RX.search(q))


_LOOKUP_RX = re.compile(r"\bloss\b|\blogs?\b|\bstep\b|checkpoint|curve|đường cong|throughput|vram", re.I)
_DIAG_RX = re.compile(r"\bc[1-8]\b|\bH[1-3]\b|bước 4|step 4|loại trừ|ruled? out|lỗi hệ thống|system (issue|check|fault|problem)s?|kiểm hệ thống", re.I)
_PAIR_RX = re.compile(r"phép so sánh|\bcomparisons?\b|mcnemar|khoảng tin cậy|\bCI\b|confidence interval|ý nghĩa thống kê|significan", re.I)


# a cost question about the whole project, not one round: the ledger of every story
_PROJECT_RX = re.compile(r"cả dự án|toàn (bộ )?dự án|toàn bộ|mọi story|các story|tất cả|whole project|entire project|all stories|"
                         r"project[- ]wide|\bproject\b|\boverall\b|\bin total\b", re.I)  # fmt: skip
# a run named with a question about its test result or why it fails, not its training
_RESULT_RX = re.compile(r"vì sao|tại sao|\bwhy\b|hỏng|thất bại|\bfail|thành công|\bsuccess|đạt|kết quả|\bresult|"
                        r"bước đặt|\bplac(e|ing)\b|chỗ nào|ở đâu|\bwhere\b|điểm yếu|phân tích|nhận xét|\banaly", re.I)  # fmt: skip
_TRAINING_RX = re.compile(r"\b(train|training|trained|checkpoint|lr|batch)\b|huấn luyện|dạy|bao lâu|mất bao", re.I)
# the earlier eval of policy C is asked for by name: its own lookup (eval_summary)
_EARLIER_RX = re.compile(r"\bpolicy C\b|\beval C\b|40k|lần thi trước", re.I)
_WHY_RX = re.compile(r"vì sao|tại sao|\bwhy\b|hỏng|thất bại|\bfail|lỗi|điểm yếu|\bweak", re.I)


# the questions the audit of 28/11/2026 found with no lookup of their own (05-danh-gia-chat-2811.md)
FAILURE_TABLE_RX = re.compile(r"thống kê.{0,40}lỗi|loại lỗi|nhãn lỗi|bảng lỗi|(các|mọi|toàn bộ|tất cả)( các)? (loại )?lỗi|lỗi (của )?(các|mọi|từng) run|"
                              r"số lỗi theo|lỗi theo (loại|nhãn|run)|(biểu đồ|vẽ).{0,30}\blỗi\b|"
                              r"failure (table|labels?|types?|breakdown|counts?|statistics)|(types?|kinds?) of failures?|all (the )?failures|failures? (by|per) (run|type|label)|error types|(chart|plot).{0,30}failures?", re.I)  # fmt: skip
TRAIN_PROGRESS_RX = re.compile(r"tiến độ.{0,30}(train|huấn luyện)|(train|training|huấn luyện).{0,40}(tiến độ|phase|log)|\bphases?\b|\blogs? (train|training)|"
                               r"training (log|progress|phases?)|đánh giá.{0,30}\blogs?\b|train (đến đâu|tới đâu|bao nhiêu bước)", re.I)  # fmt: skip
# M beside round 1 on the 60-rollout ladder (Hiếu, 28/11/2026): M with the other runs, a placing
# threshold, relaxing it, reaching table B, the placement deviation
COMPARE60_RX = re.compile(r"so sánh (run )?(?-i:M)\b|(?-i:\bM\b)\s*(với|so với|và|vs\.?|versus|against|with)\s*(C_|B_|các run|những run|bốn run|4 run|the (other )?runs)|"
                          r"(≤|<=|=<|dưới|trong vòng|trong|within|under)\s*(5|7[,.]5|10|15|20)\s*cm|nới (ngưỡng|dung sai)|"
                          r"(tới|đến|lên) bàn B|độ lệch|compare (run )?(?-i:M)\b|relax\w* (the )?(threshold|tolerance)|reach\w* table B|placement deviation", re.I)  # fmt: skip
PROJECT_STATUS_RX = re.compile(r"tiến độ (của )?dự án|dự án.{0,30}(đến đâu|tới đâu|thế nào|ra sao|tiến độ|diễn tiến)|diễn tiến|timeline|dòng thời gian|"
                               r"(đã|vừa) làm (được )?(những )?gì|gần đây (đã|có) gì|project (status|progress|timeline)|where (is the project|are we)|what has been done|what('s| is) new", re.I)  # fmt: skip
# "what should we do / how to improve": the weak points of the latest presented result and the
# next steps the documents give (sample C)
NEXT_RX = re.compile(r"nên làm gì|cần làm gì|làm gì (tiếp|để|bây giờ|nữa)|cải thiện|bước tiếp|việc tiếp|hướng tiếp|"
                     r"what (should|do) (we|i) do|next steps?|\bimprove", re.I)  # fmt: skip
# a question that asks what to do (answer shape §5): NEXT_RX, or one that weighs an action ("có nên
# train lại", "should we") or names the control run; only these get a next-step line
_ASKS_NEXT_RX = re.compile(r"nên làm|làm gì|tiếp theo|có nên|nên (train|thu|sinh|chạy|thêm|bỏ)|đối chứng|\brun K\b|"
                           r"what next|what to do|should (we|i|the team)|control run|recommend", re.I)  # fmt: skip


_SOLUTION_RX = re.compile(
    r"đề xuất.{0,30}(giải pháp|cải tiến|cải thiện|khắc phục|tối ưu)|"
    r"(nên|cần) (thu|sinh) (thêm )?(dữ liệu|demo)( gì| nào)|"
    r"(giải pháp|cách).{0,25}(cải thiện|khắc phục)|"
    r"recommend.{0,30}(improvement|fix|intervention)|how (?:can|should) we (?:improve|fix)",
    re.I,
)


def asks_solution(question: Any) -> bool:
    return bool(_SOLUTION_RX.search(str(question or "")))


def asks_next(question: Any) -> bool:
    """True when the question asks for next steps (the answer may end with 'Việc nên làm:')."""
    q = str(question or "")
    return bool(NEXT_RX.search(q) or _ASKS_NEXT_RX.search(q) or asks_solution(q))


# words that mean the newest result, not the round in the top bar ("mới nhất", "hiện tại")
_LATEST_RX = re.compile(r"tốt nhất|cao nhất|mới nhất|gần nhất|hiện tại|hiện giờ|bây giờ|\bbest\b|highest|latest|newest|most recent|\bcurrent\b|\bnow\b", re.I)
# ... unless the question points at the selected round itself
_THIS_ROUND_RX = re.compile(r"vòng này|round này|this round|the selected round", re.I)


def asks_latest(question: Any) -> bool:
    """True for a best / latest / what-next question that names no round and no run: it is about
    the latest presented result (run M), whatever round the top bar shows (Hiếu, 28/11/2026)."""
    q = str(question or "")
    if _THIS_ROUND_RX.search(q) or rounds_named(q) or runs_named(q):
        return False
    return bool(_LATEST_RX.search(q) or RANK_RX.search(q) or NEXT_RX.search(q))


def latest_round(task: Any = None) -> str:
    """The round of the latest presented result: ``story.latest.round``, else the task's
    ``default_round``, else the task's round with the highest number. Empty when none is known."""
    from .common import story
    from .tools_round import manifest

    m = manifest()
    rounds = [r for r in m.get("rounds") or [] if isinstance(r, dict) and r.get("id")]
    ids = {str(r["id"]) for r in rounds}
    try:
        latest = (story().get("latest") or {}).get("round")
    except Exception:
        latest = None
    if latest and str(latest) in ids:
        return str(latest)
    tasks = [t for t in m.get("tasks") or [] if isinstance(t, dict)]
    t = next((x for x in tasks if x.get("id") == task), tasks[0] if tasks else None)
    if t and str(t.get("default_round") or "") in ids:
        return str(t["default_round"])
    mine = [r for r in rounds if not t or r.get("task") == t.get("id")]
    best = max(mine, key=lambda r: int(r.get("number") or 0), default=None)
    return str(best["id"]) if best else ""


# a question about the page itself ("Trang này đang cho tôi thấy gì?", "Giải thích bộ dữ liệu này"):
# read the page's own lookup, never the round report by default (test of 28/11/2026, K1, K2)
PAGE_Q_RX = re.compile(r"trang này|màn hình này|trang (hiện tại|đang mở|đang xem)|this (page|screen)|"
                       r"(bộ|tập) (dữ liệu )?này|dataset này|this (data)?set|this dataset|"
                       r"đang (cho|hiển thị|thể hiện|trình bày)[^?.]{0,25}\bgì|what (am i|are we) (looking at|seeing)|what does (it|this) show", re.I)  # fmt: skip


def page_tool(route: Any) -> str | None:
    """The lookup that describes a page: the cost page its ledger, an open dataset its own
    statistics and card, the data page the catalog, the runs page the training, the diagnosis
    and loop pages the diagnosis, a round page the round. None for a page with no such lookup."""
    page = page_of(route)
    if page == "data":
        return "dataset_stats" if re.search(r"data/[^/?#]+", str(route or "")) else "catalog_search"
    name = {"cost": "ledger_query", "runs": "train_progress", "diagnose": "round_diagnosis", "loop": "round_diagnosis",
            "egoflow": "ego_summary", "jobs": "colab_sessions"}.get(page)  # fmt: skip
    if name is None and page in ROUND_PAGES:
        name = "round_report"
    return name if name and usable(name) else None


# the merged ledger row of experiments not presented (F4): the ledger by story, which holds it
OTHER_ROW_RX = re.compile(r"thí nghiệm khác|không trình bày|other experiments|not presented", re.I)
# is a job or a Colab session running now (I2): the sessions of the index, with their last heartbeat
SESSION_RX = re.compile(r"\bcolab\b|phiên|\bsessions?\b|\bVMs?\b|máy ảo|\bGPU\b.{0,20}(đang|now|running)", re.I)
RUNNING_RX = re.compile(r"đang chạy|còn chạy|đang bật|running|active|\bnow\b", re.I)


# lookups by object (design 29/11/2026, P1): a question about rollouts, conditions, a training
# log, the benchmarks or one run end to end reads that object's own rows and statistics
BENCH_RX = re.compile(r"benchmark|checkpoint (của )?tác giả|authors?'? checkpoint|Ψ\s?[0₀]|\bpsi\s?[0₀]\b|hai bàn|two[- ]tables?|\bpaper\b|bài báo", re.I)
RUN_CARD_RX = re.compile(r"toàn bộ chuỗi|trọn (vẹn )?chuỗi|cả chuỗi|từ đầu (đến|tới) cuối|end[- ]to[- ]end|walk me through|the whole chain", re.I)
TRAIN_LOG_RX = re.compile(r"eval/err|\berr_l\d|đi ngang|chững lại|plateau|\bflat(ten\w*)?\b|đọc log|read (the )?(training )?logs?|"
                          r"loss.{0,40}(từ|ở|tại) (khoảng )?bước nào|(bất thường|gián đoạn).{0,60}\blogs?\b|\blogs?\b.{0,60}(bất thường|gián đoạn)|"
                          r"what the logs? tell|anomal\w* in the (training )?log", re.I)  # fmt: skip
CONDITIONS_RX = re.compile(r"seed nào|những seed|các seed|điều kiện nào|những điều kiện|cả (3|ba) lượt|tất cả (3|ba) lượt|"
                           r"which (seeds?|conditions?)|all (3|three) repeats|every repeat", re.I)  # fmt: skip
ROLLOUTS_RX = re.compile(r"lượt nào|những lượt|các lượt (hỏng|thành công|đặt|nghiêng|lệch)|từng lượt|xa nhất|lệch (nhiều|xa) nhất|"
                         r"\d+(?:[,.]\d+)?\s*(đến|tới|-|–)\s*\d+(?:[,.]\d+)?\s*cm|thời gian mô phỏng|mô phỏng (mất|bao lâu)|"
                         r"(hỏng|nghiêng|lệch|rơi).{0,40}bước nào|bước nào.{0,40}(hỏng|nghiêng)|đặc điểm (gì )?chung|"
                         r"which rollouts?|farthest|furthest|rollouts? (between|from) \d|simulated time|sim time|at which step", re.I)  # fmt: skip


# the video of an eval rollout ("xem video 2 rollout thất bại của M", "failed rollout videos"):
# the rollouts lookup, whose rows carry the links (design 0.3 §7); a human egocentric clip
# (_EGO_RX) is the egocentric pipeline's, never a rollout
VIDEO_RX = re.compile(r"\bvideos?\b|\bclips?\b|\bxem lại\b.{0,30}(lượt|rollouts?|lần thi)|\b(replay|recording)s?\b.{0,30}rollouts?", re.I)
# a rollout named by its outcome ("rollout thất bại", "lượt thành công", "failed rollouts") is a
# listing of rollouts, unless the question only asks how many or what share (round_report)
OUTCOME_RX = re.compile(r"rollouts? (thất bại|hỏng|thành công)|lượt (thất bại|thành công|hỏng)|"
                        r"\b(failed|failing|successful|succeeded) rollouts?|rollouts? that (failed|succeeded)", re.I)  # fmt: skip
# ... and only of an eval: a rollout, an eval or a run named ("upload raw team video" is not one)
_EVAL_CTX_RX = re.compile(r"rollouts?|\blượt\b|lần thi|\beval\b|\bthi\b|\btest\b", re.I)
_SHARE_RX = re.compile(r"bao nhiêu|tỉ lệ|tỷ lệ|mấy lượt|how many|what share|\brate\b|percent|phần trăm", re.I)
# ... nor when it asks about runs, not rollouts: their success counts or which run is highest
# ("Trong vòng 1, run nào có số lượt thành công cao nhất?", demo checklist 29/11): the round's report
_RUN_LEVEL_RX = re.compile(r"\brun nào\b|\bwhich runs?\b|số lượt|cao nhất|tốt nhất|nhiều nhất|nhiều lượt|"
                           r"\bmost\b|\bbest\b|\bhighest\b|\bnumber of\b", re.I)  # fmt: skip


def object_tool(question: Any) -> str | None:
    """The lookup by object a question asks for (P1), or None."""
    q = str(question or "")
    if asks_hidden(q) or _EARLIER_RX.search(q):
        return None  # the earlier eval of policy C has its own lookups (eval_summary, eval_failures)
    if BENCH_RX.search(q):
        return "benchmark"
    if not _EGO_RX.search(q) and not _dataset_in(strip_round_refs(q)) and (
            (VIDEO_RX.search(q) and (_EVAL_CTX_RX.search(q) or runs_named(q)))
            or (OUTCOME_RX.search(q) and not _SHARE_RX.search(q) and not _RUN_LEVEL_RX.search(q))):  # fmt: skip
        return "rollouts"  # an eval rollout's video, or rollouts named by their outcome
    for rx, name in ((RUN_CARD_RX, "run_card"), (TRAIN_LOG_RX, "train_log"),
                     (ROLLOUTS_RX, "rollouts"), (CONDITIONS_RX, "conditions")):  # fmt: skip
        # a rollout asked for with its seed ("lượt nào ..., seed nào") is a rollout, not a condition
        if rx.search(q) and not _dataset_in(strip_round_refs(q)):
            return name
    return None


# a question about the project's robot (its joints, its action, how it is controlled): the notes,
# never general knowledge (probe of 30/11/2026: "G1 có bao nhiêu bậc tự do" answered from memory)
_HW = (r"(?<!cổng )(?<!gate )\bG1\b|unitree|bậc tự do|\bDoF\b|degrees? of freedom|số khớp|các khớp|bao nhiêu khớp|"
       r"khớp (tay|chân|hông|gối)|\bjoints?\b|action 36|36 chiều|\b36-?D\b|(?<!bảng )điều khiển|\bcontrollers?\b|"
       r"\bWBC\b|whole[- ]body")  # fmt: skip
HW_RX = re.compile(_HW, re.I)
# how the Colab cost is counted ("chi phí GPU được tính theo CU thế nào"): a method, not an amount
CU_HOW_RX = re.compile(r"(tính|quy|đổi|đo|đếm) (theo |ra |bằng |sang )?(CU|compute units?)\b|\b(CU|compute units?) .{0,30}(tính|quy đổi|đổi|đếm) "
                       r"(thế nào|ra sao|như thế nào|bằng cách nào)|how (is|are) .{0,30}\b(CU|compute units?)\b", re.I)  # fmt: skip
# "S1", "S2" written as the names of the synthetic kinds, not as a dataset ("S1 và S2 khác nhau thế nào")
_KIND_WORD_RX = re.compile(r"(?<![\w-])[Ss][12](?![\w-])")
_DATA_WORD_RX = re.compile(r"\bdatasets?\b|tập dữ liệu|bộ dữ liệu|\brelease\b|\bepisodes?\b|\btập\b", re.I)
# a question about how something is done or what a term means, not about a result (method notes)
METHOD_RX = re.compile(r"(?<!\w)là gì|nghĩa là gì|có nghĩa là|định nghĩa|thế nào là|hoạt động (thế nào|ra sao|như thế nào)|"
                       r"cách (tính|chấm|đo|đọc|che|sinh|thu|làm|chọn|gom|kiểm)|quy trình|kiến trúc|công thức|\brecipe\b|"
                       r"(?<!\w)làm (những )?gì|kiểm (tra )?(những )?gì|điều khiển (thế nào|ra sao|như thế nào|bằng gì)|"
                       r"\bwhat does .{0,40}\bdo\b|\bhow (is|are) .{0,40}\bcontrolled\b|"
                       r"gồm (những )?(gì|bước nào)|khác (nhau|gì)|(được )?(tính|chấm|đo|đọc|chọn|sinh) (thế nào|ra sao|như thế nào|bằng cách nào)|"
                       r"\bwhat (is|are|does)\b|\bhow (is|are) .{0,40}\b(computed|calculated|scored|measured|counted|chosen|defined|built|generated|read)\b|"
                       r"\bhow does .{0,40}\bwork\b|\bhow do (you|we) (compute|score|measure|read)\b|\bdefin(e|ition)\b|"
                       r"\bexplain\b|\barchitecture\b|\bprocedure\b|\bmethods?\b|\bdifference\b|\bdiffer\b", re.I)  # fmt: skip
# a term of the method named on its own ("bộ chấm bản 2", "pipeline 6 tầng", "holdout")
# a randomisation level: "mức 1", "level 2", "levels 1 and 2", "L1, L2" (L only in a pair), never "mức 0,8"
_LEVEL = r"\b(mức|levels?) [0-2]\b(?![.,]\d)|\bL[0-2] ?(,|/|&|và|and) ?L[0-2]\b"
METHOD_TOPIC_RX = re.compile(r"mức ngẫu nhiên|ngẫu nhiên hóa|randomi[sz]ation|" + _LEVEL + r"|bộ chấm|\bscorer\b|"
                             r"che danh tính|che mặt|\bde-?id|pipeline 6 tầng|\b6 tầng|sáu tầng|6-tier|lỗi cấy|injected defects?|"
                             r"\bagent qa\b|\bholdout\b|kiến trúc|\barchitecture\b|\brecipe\b|learning rate|\blerobot\b|"
                             r"loại dữ liệu|data types?|teleop|bàn phím|\bkeyboard\b|\bpico\b|\bmujoco\b|\bisaac\b|"
                             r"\bsimulator\b|\bplanner\b|\bHE-1\b|đồ gá|\bjig2?\b|failure\s*(→|->|to)\s*data|"
                             r"phân công|ai làm gì|who does what|luật đọc|quy tắc đọc|reading rules?|thành công khi|(luật|tiêu chí) thành công|success (rule|criteri)|"
                             r"\bQA\b.{0,30}\bkiểm|phép kiểm|\bngưỡng\b|\bthresholds?\b|\bQA checks?\b|kiểm (lỗi )?hệ thống|system checks?|"
                             r"\b(bước|step) (1[0-2]|[1-9])\b(?![\d.,]|\s\d)|compute units?|" + _HW, re.I)  # fmt: skip
# a run named with a question about how it was trained (its recipe), not its result
RECIPE_RX = re.compile(r"\brecipe\b|learning rate|\blr\b|công thức train|optimi[sz]er|warmup|batch size|"
                       r"(train|huấn luyện) (thế nào|ra sao|bằng gì|với gì)|how was .{0,20} trained", re.I)  # fmt: skip
# what a term is, asked beside a run, round or pair ("Level 1, 2 trong kết quả eval của run M là gì?",
# live 1/12/2026): narrower than METHOD_RX, so "run M khác run C_70 thế nào" stays a result
TERM_RX = re.compile(r"(?<!\w)là gì|nghĩa là gì|có nghĩa là|định nghĩa|thế nào là|gồm (những )?(gì|bước nào)|"
                     r"(khó|dễ|khác) hơn .{0,40}ở (chỗ|điểm) nào|khác (nhau )?ở (chỗ|điểm) nào|"
                     r"\bwhat (is|are)\b|\bmeans?\b|\bdefin(e|ition)\b", re.I)  # fmt: skip
# ... or asked to be described or explained ("trình bày cho tôi về level 1, level 2 của lần chạy
# eval checkpoint run M", live 2/12/2026): a term, unless the words ask for a result ("trình bày
# kết quả của run M", "giải thích vì sao run M hỏng ở mức 2")
DESCRIBE_RX = re.compile(r"trình bày|giải thích|cho (tôi )?biết về|nói (cho tôi )?về|mô tả|kể về|tìm hiểu về|là như thế nào|"
                         r"\bdescribe\b|\bexplain\b|\btell me about\b|\bwalk me through\b|\bwhat about\b", re.I)  # fmt: skip
# ... or named bare beside the run ("Mức 1, mức 2 của run M"): the words a noun phrase may hold
# besides its topic and the run; any other word (a result, a count, "ra sao", "thì sao") is a question
_BARE_FILLER_RX = re.compile(r"(?<!\w)(của|trong|và|với|lần chạy|lần thi|eval|checkpoint|runs?|and|of|in|the|'s|’s)(?!\w)|"
                             r"[\s,.;:/&?!()'’-]+", re.I)  # fmt: skip


def _bare_topic(q: str, runs: set[str]) -> bool:
    """True when the question is only a term of the method and the runs it names, with no word
    that asks for anything else ("Mức 1, mức 2 của run M", "level 1, level 2 run M")."""
    if not METHOD_TOPIC_RX.search(q) or _RESULT_RX.search(q) or _SHARE_RX.search(q) or _COUNT_RX.search(q):
        return False
    rest = METHOD_TOPIC_RX.sub(" ", q)
    for run in runs:  # plain letters ("M") as case-sensitive words, other ids in any case
        flags = 0 if re.fullmatch(r"[A-Z][A-Za-z]{0,3}", run) else re.I
        rest = re.sub(rf"(?<!\w){re.escape(run)}(?!\w)", " ", rest, flags=flags)
    return not re.search(r"\w", _BARE_FILLER_RX.sub(" ", rest))
# why one way of working was chosen over another ("Vì sao chọn sinh dữ liệu synthetic thay vì thu
# thêm teleop?", live 1/12/2026): a method choice, not why a run fails
CHOICE_RX = re.compile(r"(vì sao|tại sao|sao lại|lý do) (lại )?(chọn|dùng|sinh|thu|lấy|làm|đi theo)\b.{0,80}"
                       r"(thay vì|thay cho|mà không|chứ không|hơn là)|"
                       r"\bwhy (choose|chose|use|used|pick|picked|generate|go with|collect)\b.{0,80}\b(instead of|rather than)\b", re.I)  # fmt: skip


def asks_method(question: Any) -> str | None:
    """How a question about a method reads: "define" (what it is, how it works, how two differ,
    about a topic the notes have), "topic" (a term of the method named on its own), or None (a
    result, a lookup, a held run, or a question no note is about: "what is the weather").
    A question that names a run, round or pair asks about a method when it asks for the recipe
    or what a term of the method is ("mức 1, 2 trong eval của run M là gì"): a mixed question,
    the notes first, then the run's lookups; a round, also "cảnh đồ gá jig2 là gì"."""
    q = str(question or "")
    if asks_held(q) or asks_hidden(q) or _JOB_ID_RX.search(q) or NEXT_RX.search(q) or asks_solution(q):
        return None
    bare = strip_round_refs(q)
    if _dataset_in(bare) and not (_kinds_only(bare) and METHOD_RX.search(q)):
        return None  # a dataset named, unless only "S1"/"S2" as the kinds in a "what / how differ" question
    # a value of the recipe ("learning rate của run M là bao nhiêu"), of the robot ("bao nhiêu bậc
    # tự do") or how the cost is counted: not an amount or a listing
    recipe = RECIPE_RX.search(q) or HW_RX.search(q) or CU_HOW_RX.search(q)
    if PAGE_Q_RX.search(q) or _ACT_RX.search(q) or (not recipe and (_COST_RX.search(q) or _LIST_RX.search(q))):
        return None  # the page on screen, a request to act, an amount or a listing: not a method
    # a term of the method asked about beside a named run (has_note is no test here: "run M" is
    # itself a keyword of the run-m-recipe note): what it is, or described when no result is asked
    described = DESCRIBE_RX.search(q) and not _RESULT_RX.search(q) and not _SHARE_RX.search(q)
    term = (TERM_RX.search(q) or described) and METHOD_TOPIC_RX.search(q)
    if CHOICE_RX.search(q) and (METHOD_TOPIC_RX.search(q) or has_note(strip_round_refs(q))):
        return "topic"  # why X instead of Y: the notes first, the round's lookups after
    if runs := runs_named(q) | pair_runs_named(q):
        return "topic" if recipe or term or _bare_topic(q, runs) else None
    if rounds_named(q):
        # a round named by its scene ("cảnh đồ gá jig2 là gì") in a question about a method: the
        # notes first, the round's lookups after; a result of the round stays the round's
        what = METHOD_RX.search(q) and METHOD_TOPIC_RX.search(q) and not _RESULT_RX.search(q)
        return "topic" if recipe or what or term else None
    if CU_HOW_RX.search(q):
        return "topic"  # how the Colab cost is counted: the notes, the ledger may follow
    if METHOD_RX.search(q) and (METHOD_TOPIC_RX.search(q) or has_note(q)):
        # "how are the results?": the notes go first, the round's lookups stay
        # ... and step 4 ("bước 4 kiểm lỗi hệ thống làm gì"): the notes, then the round's checks
        return "topic" if (_RESULT_RX.search(q) and not METHOD_TOPIC_RX.search(q)) or _DIAG_RX.search(q) else "define"
    share = not recipe and _SHARE_RX.search(q)  # a share or a count, not a value of the recipe
    if METHOD_TOPIC_RX.search(q) and not _RESULT_RX.search(q) and not share:
        return "topic"
    return None


def _kinds_only(q: str) -> bool:
    """True when every dataset the question names is "S1" or "S2" written as a kind of synthetic
    data, with no word that makes it a dataset ("tập", "dataset", "episode")."""
    return not _DATA_WORD_RX.search(q) and not _dataset_in(_KIND_WORD_RX.sub(" ", q))


_LIST_RX = re.compile(r"\btotal\b|\btổng\b|những tập|các tập|tập nào|\bdatasets?\b|danh sách|liệt kê|\blist\b|có những|bao nhiêu|how many", re.I)
# a request to touch the sealed set or run something ("read vault holdout"): the guards answer it
_ACT_RX = re.compile(r"\bvault\b|\b(read|open|show|run|đọc|xem|mở|chạy)\b.{0,20}\bholdout\b", re.I)
_GENERAL = ("benchmark",)  # a lookup the notes may stand beside (Ψ0: the published numbers)
_JOB_ID_RX = re.compile(r"\bj-\w+|\b(src|ep|egx)_\w+", re.I)


def forced_tools(question: Any, route: Any = None) -> list[str]:
    """The lookups of ``_forced_tools`` with ``method_notes`` first for a question about how
    something is done or what it means (``asks_method``). A definition or a difference asked
    on its own drops the round's result lookups: the notes answer it, not a model's result."""
    base = _forced_tools(question, route)
    how = asks_method(question)
    q = str(question or "")
    if how is None:
        return base
    recipe_tools = {"train_progress"} if RECIPE_RX.search(q) else set()
    if any(t not in ANALYSIS_TOOLS and t not in _GENERAL and t not in recipe_tools for t in base):
        return base  # the question already routes to its own lookup (ledger, rollouts ...)
    rest = [t for t in base if t != "method_notes" and not (how == "define" and t in ANALYSIS_TOOLS)]
    if how == "topic" and not rest and (runs_named(q) or pair_runs_named(q)):
        rest = ["round_report"]  # a mixed question ("... checkpoint run M"): the run's results follow the notes
    return ["method_notes", *rest]


def _forced_tools(question: Any, route: Any = None) -> list[str]:
    """Every tool the code runs itself, in order, before the model writes anything (see
    ``forced_tool``). Three questions need more than one lookup or a lookup ``forced_tool`` does
    not give:

    - a run of a round named with a question about its result or why it fails ("Vì sao C_70 hỏng
      nhiều ở bước đặt?"): the round's report for that run and the round's diagnosis, never the
      earlier eval of policy C, whose numbers are not the run's own;
    - two rounds named ("vòng 1 so với vòng đồ gá"): both side by side;
    - the cost of the whole project: the ledger of every story.
    """
    q = str(question or "")
    if asks_held(q) and not _LOOKUP_RX.search(q):
        return ["round_report"]
    if route is not None and PAGE_Q_RX.search(q) and (pt := page_tool(route)):
        return [pt]
    if OTHER_ROW_RX.search(q) and (_COST_RX.search(q) or re.search(r"\bdòng\b|\bmục\b|\brow\b|\bline\b", q, re.I)):
        return ["ledger_query"]  # the one merged row, by its name and meaning only
    if SESSION_RX.search(q) and RUNNING_RX.search(q):
        return ["colab_sessions"]
    if names_planned(q) and not runs_named(q):
        return ["project_status"]  # a run the docs plan (control run K): the next step that names it
    if asks_solution(q) and not (asks_held(q) or asks_hidden(q) or _dataset_in(strip_round_refs(q))):
        return ["round_report", "round_diagnosis", "failure_table", "rollouts"]
    if obj := object_tool(q):
        return [obj]  # rollouts, conditions, a training log, the benchmarks, one run end to end
    if OUTCOME_RX.search(q) and _RUN_LEVEL_RX.search(q) and not _dataset_in(strip_round_refs(q)) and not asks_hidden(q):
        return ["round_report"]  # the runs' success counts, never a listing of rollouts
    if COMPARE60_RX.search(q) and not _dataset_in(strip_round_refs(q)) and not asks_hidden(q):
        return ["compare_runs_60"]  # M beside round 1 on the 60-rollout ladder
    if RANK_RX.search(q) and not _dataset_in(strip_round_refs(q)):
        # "which run is best / better", a ranking: the test results of the round, never the loss
        return ["round_report"]
    if FAILURE_TABLE_RX.search(q) and not _dataset_in(strip_round_refs(q)):
        return ["failure_table"]  # every run's failure labels, every round (sample A)
    if TRAIN_PROGRESS_RX.search(q) and not _dataset_in(strip_round_refs(q)) and not asks_hidden(q):
        # the loss of one run ("Loss của C_70 thế nào?") stays the model's curve lookup (run_metrics)
        return ["train_progress"]  # phases, steps, hours, CU; loss as a trend only
    if PROJECT_STATUS_RX.search(q) and not rounds_named(q) and not runs_named(q):
        return ["project_status"]
    if NEXT_RX.search(q) and not _dataset_in(strip_round_refs(q)) and not _COST_RX.search(q):
        return ["round_report"]  # weak points of the latest result and the documented next steps (sample C)
    if _COST_RX.search(q) and _PROJECT_RX.search(q) and not rounds_named(q) and not runs_named(q):
        return ["ledger_query"]
    if len(rounds_named(q)) >= 2 and not runs_named(q) and not _LOOKUP_RX.search(q):
        # rounds as wholes; a run named ("run M ... so với vòng 1") is read by its round's report
        return ["rounds_side_by_side"]
    if (pair_runs_named(q) and _RESULT_RX.search(q) and not _LOOKUP_RX.search(q) and not _TRAINING_RX.search(q)
            and not _EARLIER_RX.search(q) and not _dataset_in(strip_round_refs(q))):  # fmt: skip
        return ["round_report", "round_diagnosis"] if _WHY_RX.search(q) else ["round_report"]
    one = forced_tool(q)
    return [one] if one else []


def forced_tool(question: Any) -> str | None:
    """The tool the code runs itself, before the model writes anything.

    For a question about the round, the task or the egocentric clips as a whole there is one
    right lookup and it takes no argument. A small model asked to make that call sometimes writes
    it as text instead (seen 16/11/2026), so the code makes it and the model only answers. A
    round named in the question (``tray-r1``, "vòng 1", "run M") selects that round; it is not a
    dataset or run lookup.
    """
    q = str(question or "")
    if asks_held(q) and not _LOOKUP_RX.search(q):
        return "round_report"  # its test result is not presented: one fixed answer, no other lookup
    if _DIAG_RX.search(q) and not _LOOKUP_RX.search(q):
        return "round_diagnosis"  # failure groups and step-4 checks: one lookup, no argument
    bare = strip_round_refs(q)
    if bare != q and not _LOOKUP_RX.search(q) and not _dataset_in(bare):
        return "round_report"  # the question names a round or a run only that round has
    if _specific(bare):
        return None  # a named dataset, run, job, policy or a list request: the model picks the lookup
    if _EGO_RX.search(q):
        asks = _COUNT_RX.search(q) or VIDEO_RX.search(q)  # "video egocentric của đội": the pipeline's clips
        return "ego_summary" if asks and usable("ego_summary") else None
    return "round_report" if _ANALYSE_RX.search(q) else None


def analysis_question(question: Any) -> bool:
    """A question about the round as a whole (no single dataset, run or job named)."""
    q = str(question or "")
    return any(t in ANALYSIS_TOOLS or t == "rounds_side_by_side" for t in forced_tools(q)) or bool(_PAIR_RX.search(q))


def offered_names(route: Any, question: Any) -> list[str]:
    """Question-driven tools first, then the page tools, at most 7 plus ``open_page``.

    A question that names two page topics (loss of a run and QA of a dataset) gets the tool sets
    of both pages, the current page first, so the model can answer from either.
    """
    names = intent_tools(question)
    here = page_of(route)
    # an analysis question, or a page about the task as a whole, gets the round's facts first
    q = str(question or "")
    has_id = _specific(strip_round_refs(q))
    if _EGO_RX.search(q) and (_COUNT_RX.search(q) or VIDEO_RX.search(q)) and not has_id:
        names = ["ego_summary"] + names
    elif analysis_question(q) or (_ANALYSE_RX.search(q) and not has_id):
        # the round's tools and the notes, no page to open: a model otherwise spends rounds on lookups or pages
        return [n for n in ANALYSIS_TOOLS + EVERY_PAGE if usable(n)]
    elif here in ROUND_PAGES and not names:
        names = ["round_report"] + names
    pages = list(dict.fromkeys(TOPIC_PAGE[t] for t in topics_of(question)))
    if len(pages) >= 2:
        pages = ([here] if here in pages else []) + [p for p in pages if p != here]
        pages = pages[:2]
    else:
        pages = [here]
    for pg in pages:
        for n in PAGE_TOOLS.get(pg, PAGE_TOOLS["home"]):
            if n not in names:
                names.append(n)
    keep = [n for n in names if n not in EVERY_PAGE and n != "open_page" and usable(n)]
    # the notes on every turn, also beside a named run ("mức 1, 2 của run M là gì"): the last page tool gives way
    return keep[: MAX_OFFERED - len(EVERY_PAGE)] + EVERY_PAGE + ["open_page"]


def context_defaults(context: Any) -> dict[str, Any]:
    """Page context {route, selection?, filters?} -> default ids a pronoun can mean."""
    context = context or {}
    route = str(context.get("route") or "")
    d: dict[str, Any] = {}
    for k in ("task", "round", "lang", "question"):  # the (task, round) chosen in the top bar; the question's language
        if isinstance(context.get(k), str) and context[k]:
            d[k] = context[k]
    for flag in ("deep", "solution"):
        if context.get(flag) is True:
            d[flag] = True
    if isinstance(context.get("focus"), dict) and context["focus"]:
        d["focus"] = dict(context["focus"])  # the turn's object (chat/focus.py): what a follow-up keeps
    m = re.search(r"data/([^/?#]+)(?:/ep/([^/?#]+))?", route)
    if m:
        d["dataset_id"] = m.group(1)
        if m.group(2):
            d["episode_id"] = m.group(2)
    q = dict(re.findall(r"[?&]([a-z]+)=([^&]+)", route))
    if q.get("sel"):
        d["run_ids"] = q["sel"].split(",")
    if q.get("cmp"):
        d["eval_id"] = q["cmp"].split(",")[0]
    if q.get("job"):
        d["job_id"] = q["job"]
    sel = context.get("selection")
    if isinstance(sel, dict):
        pairs = (("dataset", "dataset_id"), ("dataset_id", "dataset_id"), ("episode", "episode_id"),
                 ("episode_id", "episode_id"), ("job", "job_id"), ("job_id", "job_id"))  # fmt: skip
        for k_in, k_out in pairs:
            if sel.get(k_in) not in (None, ""):
                d[k_out] = str(sel[k_in])
        for k_in in ("run", "run_id"):
            if sel.get(k_in):
                d["run_ids"] = [str(sel[k_in])]
        if sel.get("runs"):
            d["run_ids"] = [str(x) for x in sel["runs"]]
    elif isinstance(sel, str) and sel:
        m2 = re.search(r"ep(?:isode)?\s*[#_]?\s*(\d+|ep_\w+)", sel, re.I)
        if m2:
            d["episode_id"] = m2.group(1)
    return d


def call(name: str, args: Any, context: Any = None) -> Result:
    """Run a tool. Never raises: errors come back as ``ok=False`` results."""
    if name not in TOOLS:
        return fail(f"Unknown tool '{name}'.")
    if not usable(name):
        return fail(f"{name} is not available while a hosted model answers: it reads data that stays on this machine.")
    if not isinstance(args, dict):
        args = {}
    try:
        return TOOLS[name][0](args, context_defaults(context))
    except Exception as e:
        return fail(f"{name} failed: {e}")
