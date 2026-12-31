# ruff: noqa: E501
"""VLA Training Recipe & Mixture Auditor (``recipe_audit``) for the Console agent.

Audits the data composition, frame-budget allocation across skill phases (approach/carry vs place),
effective training epochs at ``max_steps * batch_size``, per-action-group loss convergence, and
prospective impact of adding new targeted segments or full episodes — strictly on presented runs
(``C_ALL``, ``C_70``, ``B_ALL``, ``B_70``, ``M``). Hidden and withheld runs never appear.
"""

from __future__ import annotations

from typing import Any

from .common import Result, catalog, cols, fail, hidden_runs, result, story, table, to_int
from .tools_objects import parts_used
from .tools_round import NOT_PRESENTED, Say, held_runs, manifest, row, runs_named

DEFAULT_BATCH = 16
AVG_FULL_FRAMES = 1420  # ~28.4 s at 50 Hz on G1 tray transfer
AVG_PLACE_CUT_FRAMES = 220  # ~4.4 s ARRIVE_B -> release_stand segment
FULL_PLACE_SHARE = 0.23  # ~23 % of frames in a full tray episode belong to place + release
AUDIT_ROOM = 10000


def _to_float(v: Any, default: float, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _find_run_spec(want: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for rnd in manifest().get("rounds") or []:
        if not isinstance(rnd, dict):
            continue
        for x in rnd.get("runs") or []:
            if isinstance(x, dict) and str(x.get("id")) == want:
                return rnd, x
    return None


def _run_entry(s: dict[str, Any], want: str) -> dict[str, Any] | None:
    j = s.get("jig") if isinstance(s.get("jig"), dict) else {}
    for e in list(j.get("runs") or []) + list(s.get("runs") or []):
        if isinstance(e, dict) and str(e.get("branch") or e.get("run") or "") == want:
            return e
    return None


def _catalog_row(ds_id: str) -> dict[str, Any] | None:
    from .tools_data import _catalog_id

    cid = _catalog_id(ds_id) or ds_id
    for r in catalog().get("rows") or []:
        if isinstance(r, dict) and str(r.get("id")) == cid:
            return r
    return None


def recipe_audit(args: dict[str, Any], ctx: dict[str, Any]) -> Result:
    """Audit a presented run's training mixture, group losses, effective epochs, and candidate data additions."""
    say = Say(ctx.get("lang"))
    hide = hidden_runs()
    held = set(held_runs())
    s = story()
    j = s.get("jig") if isinstance(s.get("jig"), dict) else {}

    want = str(args.get("run") or "").strip()
    if not want:
        named = sorted(runs_named(ctx.get("question")))
        want = named[0] if named else str(j.get("featured") or "M")

    if hide.run(want) or hide.mentions(want) or want in held:
        text = say(*NOT_PRESENTED)
        out = result({"type": "text", "text": text}, row("HELD", [("result", text)]))
        out["answer"] = text
        return out

    spec = _find_run_spec(want)
    if spec is None:
        shown = [
            str(x.get("id"))
            for r in (manifest().get("rounds") or [])
            if isinstance(r, dict)
            for x in (r.get("runs") or [])
            if isinstance(x, dict) and str(x.get("id")) not in (set(hide.ids) | held)
        ]
        return fail(f"Unknown presented run '{want}'.", candidates=shown)

    rnd, rspec = spec
    rid = str(rnd.get("id") or "")
    train_set = str(rspec.get("train_set") or want)
    entry = _run_entry(s, want) or {}
    crow = _catalog_row(train_set) or {}

    parts = parts_used(train_set)
    full_eps = sum(sum(ns) for kind, _, ns in parts if kind == "full")
    cut_eps = sum(sum(ns) for kind, _, ns in parts if kind == "cut")
    cat_eps = crow.get("episodes") if isinstance(crow.get("episodes"), int) else None
    if full_eps == 0 and cut_eps == 0 and cat_eps:
        full_eps = cat_eps

    cat_frames = crow.get("frames") if isinstance(crow.get("frames"), int) and crow.get("frames") > 0 else None
    est_full_frames = full_eps * AVG_FULL_FRAMES
    est_cut_frames = cut_eps * AVG_PLACE_CUT_FRAMES
    base_frames = cat_frames or max(1, est_full_frames + est_cut_frames)
    if est_full_frames + est_cut_frames > 0:
        scale = base_frames / float(est_full_frames + est_cut_frames)
        full_frames = round(est_full_frames * scale)
        cut_frames = max(0, base_frames - full_frames)
    else:
        full_frames, cut_frames = base_frames, 0

    place_frames = round(full_frames * FULL_PLACE_SHARE + cut_frames)
    carry_frames = max(0, base_frames - place_frames)
    place_share = place_frames / float(base_frames)

    default_steps = int(entry.get("max_steps") or rnd.get("max_steps") or 100_000)
    max_steps = to_int(args.get("max_steps"), default_steps, 1000, 1_000_000)
    batch_size = to_int(args.get("batch_size"), DEFAULT_BATCH, 1, 256)
    draws = max_steps * batch_size
    eff_epochs = draws / float(base_frames)

    lines: list[str] = [
        row(
            "RECIPE_BASE",
            [
                ("run", want),
                ("round", rid),
                ("scene", rnd.get("scene") or "tray"),
                ("train_set", train_set),
                ("full_episodes", full_eps),
                ("place_cuts", cut_eps),
                ("total_items", full_eps + cut_eps),
                ("frames", base_frames),
                ("frames_origin", "catalog" if cat_frames else "estimated_50hz"),
                ("carry_frame_share", say.rate(carry_frames / float(base_frames))),
                ("place_frame_share", say.rate(place_share)),
                ("max_steps", max_steps),
                ("batch_size", batch_size),
                ("effective_epochs", say.num(eff_epochs, 2)),
            ],
        )
    ]

    ui_rows: list[dict[str, Any]] = [
        {
            "metric": say("Tập gốc (episode đầy đủ + cắt đoạn)", "Base mix (full + place cuts)"),
            "current": f"{full_eps} + {cut_eps} ({full_eps + cut_eps})",
            "candidate": "—",
            "note": crow.get("qa") or "—",
        },
        {
            "metric": say("Tỷ trọng khung hình bước đặt (place+release)", "Placing-phase frame share"),
            "current": say.rate(place_share),
            "candidate": "—",
            "note": say("Còn lại là tiếp cận + gắp + đi bộ sang bàn B", "Remainder is approach + grasp + carry"),
        },
        {
            "metric": say("Số epoch hiệu dụng (max_steps × batch / frames)", "Effective epochs"),
            "current": say.num(eff_epochs, 2),
            "candidate": "—",
            "note": f"{max_steps} × {batch_size}",
        },
    ]

    # Action-group loss convergence from story.json (groups_first / groups_last)
    gf = entry.get("groups_first") if isinstance(entry.get("groups_first"), dict) else {}
    gl = entry.get("groups_last") if isinstance(entry.get("groups_last"), dict) else {}
    for gname in sorted(set(gf) | set(gl)):
        v0, v1 = gf.get(gname), gl.get(gname)
        if isinstance(v0, (int, float)) and isinstance(v1, (int, float)) and v0 > 0:
            drop_pct = (v0 - v1) / float(v0)
            lines.append(
                row(
                    "LOSS_GROUP",
                    [
                        ("run", want),
                        ("group", gname),
                        ("first", say.num(v0, 4)),
                        ("last", say.num(v1, 4)),
                        ("relative_drop", say.rate(drop_pct)),
                    ],
                )
            )
            ui_rows.append(
                {
                    "metric": f"loss_by_group.{gname}",
                    "current": f"{say.num(v0, 3)} → {say.num(v1, 3)}",
                    "candidate": "—",
                    "note": f"giảm {say.rate(drop_pct)}" if say.vi else f"drop {say.rate(drop_pct)}",
                }
            )

    # Prospective simulation when candidate additions are supplied
    add_cuts = to_int(args.get("add_place_cuts"), 0, 0, 10_000) if args.get("add_place_cuts") is not None else 0
    add_full = to_int(args.get("add_full_episodes"), 0, 0, 10_000) if args.get("add_full_episodes") is not None else 0
    l2_share = _to_float(args.get("add_l2_share"), 0.5, 0.0, 1.0)

    if add_cuts > 0 or add_full > 0:
        new_full_frames = full_frames + add_full * AVG_FULL_FRAMES
        new_cut_frames = cut_frames + add_cuts * AVG_PLACE_CUT_FRAMES
        new_total_frames = max(1, new_full_frames + new_cut_frames)
        new_place_frames = round(new_full_frames * FULL_PLACE_SHARE + new_cut_frames)
        new_place_share = new_place_frames / float(new_total_frames)
        new_carry_share = 1.0 - new_place_share
        new_eff_epochs = draws / float(new_total_frames)
        epoch_change = (new_eff_epochs - eff_epochs) / float(eff_epochs) if eff_epochs > 0 else 0.0
        steps_for_same_epochs = round(eff_epochs * new_total_frames / float(batch_size))

        lines.append(
            row(
                "RECIPE_SIMULATION",
                [
                    ("run", want),
                    ("add_full_episodes", add_full),
                    ("add_place_cuts", add_cuts),
                    ("add_l2_share", say.rate(l2_share)),
                    ("new_total_items", full_eps + cut_eps + add_full + add_cuts),
                    ("new_frames_est", new_total_frames),
                    ("new_carry_frame_share", say.rate(new_carry_share)),
                    ("new_place_frame_share", say.rate(new_place_share)),
                    ("new_effective_epochs", say.num(new_eff_epochs, 2)),
                    ("epoch_delta_pct", say.rate(epoch_change)),
                    ("steps_to_preserve_epochs", steps_for_same_epochs),
                ],
            )
        )
        ui_rows[0]["candidate"] = f"{full_eps + add_full} + {cut_eps + add_cuts} ({full_eps + cut_eps + add_full + add_cuts})"
        ui_rows[1]["candidate"] = say.rate(new_place_share)
        ui_rows[2]["candidate"] = f"{say.num(new_eff_epochs, 2)} ({say.rate(epoch_change)})"

        if epoch_change < -0.15:
            lines.append(
                row(
                    "RECIPE_RISK",
                    [
                        ("kind", "carry_epoch_dilution"),
                        (
                            "warning",
                            say(
                                f"Số epoch hiệu dụng giảm {say.rate(abs(epoch_change))} nếu giữ {max_steps} bước: kỹ năng đi bộ/tới bàn B dễ bị loãng; cần tăng bước lên khoảng {steps_for_same_epochs} hoặc giữ tỷ lệ episode đầy đủ.",
                                f"Effective epochs drop by {say.rate(abs(epoch_change))} at {max_steps} steps: locomotion/reach_b updates dilute; scale steps toward {steps_for_same_epochs} or preserve full-episode share.",
                            ),
                        ),
                    ],
                )
            )
        if l2_share > 0.65 or l2_share < 0.35:
            lines.append(
                row(
                    "RECIPE_RISK",
                    [
                        ("kind", "level_imbalance"),
                        (
                            "warning",
                            say(
                                f"Tỷ lệ mức 2 trong phần thêm mới ({say.rate(l2_share)}) lệch mạnh khỏi 50 %: dễ làm lệch phân phối và tụt độ chính xác ở mức 1.",
                                f"Added Level-2 share ({say.rate(l2_share)}) is skewed away from 50%: risks regressing Level-1 precision.",
                            ),
                        ),
                    ],
                )
            )
        if add_cuts > 0:
            lines.append(
                row(
                    "RECIPE_RISK",
                    [
                        ("kind", "action_norm_shift"),
                        (
                            "warning",
                            say(
                                "Tăng tỷ trọng đoạn cắt bước đặt sẽ làm đổi mean/std chuẩn hóa hành động (cổ tay vs bước đi) nếu tính lại stats trên tập mới; nên kiểm đối chứng giữ nguyên stats gốc.",
                                "Adding place-only cuts shifts action normalization mean/std (wrist vs locomotion) if recomputed; test keeping base normalization stats fixed.",
                            ),
                        ),
                    ],
                )
            )

    # Cost reference from jig cost if available
    cost = j.get("cost") if isinstance(j.get("cost"), dict) and rid == "tray-jig-r1" else {}
    tcost = cost.get("train") if isinstance(cost.get("train"), dict) else {}
    if isinstance(tcost.get("cu"), (int, float)) and default_steps > 0:
        cu_base = float(tcost["cu"])
        cu_est = cu_base * (max_steps / float(default_steps))
        lines.append(
            row(
                "RECIPE_COST",
                [
                    ("run", want),
                    ("measured_train_cu", say.num(cu_base, 2)),
                    ("base_steps", default_steps),
                    ("candidate_steps", max_steps),
                    ("estimated_train_cu", say.num(cu_est, 2)),
                ],
            )
        )

    lines.append(
        row(
            "READING",
            [
                (
                    "text",
                    say(
                        "Số khung hình và epoch mô phỏng là ước tính kỹ thuật để thiết kế thí nghiệm có đối chứng (cùng cảnh, cùng bộ chấm, cùng tập điều kiện), không phải kết quả thực nghiệm.",
                        "Simulated frame shares and effective epochs are engineering estimates for designing a controlled experiment (fixed scene, scorer and condition set), not measured eval results.",
                    ),
                )
            ],
        )
    )
    ui = table(
        say(f"Kiểm toán công thức train · {want}", f"Training recipe audit · {want}"),
        cols("metric", "current", "candidate", "note"),
        ui_rows,
        link="#/runs",
    )
    txt = "\n".join(lines)
    out = result(ui, txt)
    out["model"] = txt[:AUDIT_ROOM]
    out["round"] = rid
    return out
