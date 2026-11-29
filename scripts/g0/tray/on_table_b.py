"""Where did the tray end in each rollout of a jig eval batch: on table B, and flat?

Primary rule ("jig rule", product owner 29/11/2026): the final tray centre (`tray_pos` of
the outcome row) lies inside table B's top, |x - table_b_center.x| <= table_depth / 2 and
|y - table_b_center.y| <= table_length / 2, and its height above the table top is within
[-Z_TOL, jig.height + Z_TOL]: a tray resting on the guides counts, as it does for the
scorer, whose `table_b` body includes the guide geoms. `jig.height` is the tallest guide
top (JigConfig.height; the chamfer slab ends there). Z_TOL is a few mm of settling and
contact slack. "Flat" is on B and tilt < cfg.tilt_max_deg, tilt = acos(R[2, 2]) of
`tray_quat`.

Second count, for the record: the stage-1 `onb.py` rule (|z - table_top_z| <= 0.03),
which is not like-for-like with the jig rule. `--json` records it per repeat as `onb_3cm` and
names the flatness rule in `flat_rule` (onb.py's tilt limit, not jig.md's flat).

Geometry: the jig env builds table B from the episode's own gap (jig_task.reset ->
write_jig_scene_mjcf(table_gap=sample.table_gap) -> mjcf.add_tables ->
scene_geometry_with_gap), so each rollout is judged against
`scene_geometry_with_gap(cfg, sample_jig_episode(cfg, jig, level, seed).table_gap)`.
`--compare-default` also applies `scene_geometry(cfg)` (the default gap) and lists the
rollouts where the two disagree.

Two proofs abort the run (exit 1) when they fail: every episode's jig target lies inside
table B's top and `jig_on_table` holds, and every successful rollout is on B under the jig
rule.

    uv run python scripts/g0/tray/on_table_b.py <eval_batch_dir> \
        [--index videos.json] [--compare-default] [--json OUT]
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from flywheel_simple.tray.config import TrayConfig
from flywheel_simple.tray.geometry import SceneGeometry, scene_geometry, scene_geometry_with_gap
from flywheel_simple.tray.jig import JigConfig, guide_boxes, jig_on_table, sample_jig_episode
from flywheel_simple.tray.predicates import quat_to_mat

# Slack around the table top and the guide top, in m: the flat trays of successes rest a
# few mm below/above the nominal top (the min and max are printed for the batch).
Z_TOL = 0.005
# The stage-1 `onb.py` rule: |z - table_top_z| <= 3 cm.
ONB_Z = 0.03
JIG_TASK_UID = "g1_wholebody_tray_transfer_jig_teleop"
SCRIPT = "scripts/g0/tray/on_table_b.py"
Key = tuple[int, int, int]


def rule_text(jig: JigConfig) -> str:
    return (
        "jig rule: final tray centre inside table B's top (|x - bx| <= table_depth/2, "
        f"|y - by| <= table_length/2) and -{Z_TOL * 100:.1f} cm <= z - table_top_z <= "
        f"{(jig.height + Z_TOL) * 100:.1f} cm (jig.height {jig.height * 100:.1f} cm + "
        f"{Z_TOL * 100:.1f} cm), i.e. on the table or resting on the guides; "
        "flat = on B and acos(R[2,2]) < tilt_max_deg"
    )


@dataclass(frozen=True)
class Rollout:
    level: int
    seed: int
    repeat: int
    row: dict[str, Any]

    @property
    def key(self) -> Key:
        return (self.level, self.seed, self.repeat)

    @property
    def label(self) -> str:
        return str(self.row["failure"] or "success")


@dataclass(frozen=True)
class Verdict:
    on_b: bool
    flat: bool
    tilt: float
    dz: float  # centre height above the table top, m
    on_b_3cm: bool  # the onb.py rule


def inside_top(cfg: TrayConfig, geo: SceneGeometry, x: float, y: float) -> bool:
    """xy lies inside table B's top."""
    return bool(
        abs(x - geo.table_b_center[0]) <= cfg.table_depth / 2
        and abs(y - geo.table_b_center[1]) <= cfg.table_length / 2
    )


def on_table_b(
    cfg: TrayConfig,
    jig: JigConfig,
    geo: SceneGeometry,
    tray_pos: list[float],
    tray_quat: list[float],
) -> Verdict:
    """Verdict of a final tray pose against `geo`: jig rule, flatness and the 3 cm rule."""
    x, y, z = (float(v) for v in tray_pos)
    rot = quat_to_mat(np.array(tray_quat, dtype=float))
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, float(rot[2, 2])))))
    dz = z - geo.table_top_z
    xy = inside_top(cfg, geo, x, y)
    on_b = xy and -Z_TOL <= dz <= jig.height + Z_TOL
    return Verdict(on_b, on_b and tilt < cfg.tilt_max_deg, tilt, dz, xy and abs(dz) <= ONB_Z)


def load_rollouts(batch: Path) -> list[Rollout]:
    """Every rollout of the batch, in runs.jsonl order, after the sanity checks."""
    out: list[Rollout] = []
    for line in (batch / "runs.jsonl").read_text().splitlines():
        run = json.loads(line)
        chunk, repeat = run["chunk"], int(run["repeat"])
        if run["attempt"] != 0:
            raise SystemExit(f"{chunk} repeat {repeat}: attempt {run['attempt']} is not 0")
        if run["missing"]:
            raise SystemExit(f"{chunk} repeat {repeat}: missing {run['missing']}")
        folder = batch / (chunk if repeat == 0 else f"{chunk}.r{repeat}")
        rows = [
            json.loads(x)
            for x in (folder / "attempt-0" / "outcomes.jsonl").read_text().splitlines()
        ]
        if len(rows) != run["n"] or len(run["seeds"]) != run["n"]:
            raise SystemExit(f"{folder}: {len(rows)} outcome rows, runs.jsonl says {run['n']}")
        for seed, row in zip(run["seeds"], rows):
            if row["seed"] != seed or row["level"] != run["level"]:
                raise SystemExit(f"{folder}: outcome (level, seed) is not the runs.jsonl order")
            if row["task_uid"] != JIG_TASK_UID:
                raise SystemExit(f"{folder}: task_uid {row['task_uid']} is not the jig task")
            out.append(Rollout(int(row["level"]), int(row["seed"]), repeat, row))
    keys = [r.key for r in out]
    if len(set(keys)) != len(keys):
        raise SystemExit("duplicate (level, seed, repeat) in runs.jsonl")
    return out


def index_ids(rollouts: list[Rollout], index: Path) -> dict[Key, int]:
    """Console index id `i` per (level, seed, repeat); total, one-to-one, same outcome."""
    entries = json.loads(index.read_text())
    ids = {(e["level"], e["seed"], e["repeat"]): int(e["i"]) for e in entries}
    if len(ids) != len(entries) or len(set(ids.values())) != len(entries):
        raise SystemExit("videos.json: (level, seed, repeat) or i is not unique")
    by_key = {r.key: r for r in rollouts}
    if set(ids) != set(by_key):
        raise SystemExit("videos.json and the outcome rows do not cover the same rollouts")
    for e in entries:
        row = by_key[(e["level"], e["seed"], e["repeat"])].row
        if bool(e["success"]) != bool(row["success"]) or e["failure"] != row["failure"]:
            raise SystemExit(f"videos.json i={e['i']}: success/failure differ from the outcome")
    return ids


def check_conditions(batch: Path, rollouts: list[Rollout]) -> None:
    """Optional: the eval set's conditions are each present with 3 repeats."""
    sets = sorted((batch.parent.parent / "eval-sets").glob("jig-m-rp_*/conditions.jsonl"))
    if not sets:
        return
    conds = {(c["level"], c["seed"]) for c in map(json.loads, sets[0].read_text().splitlines())}
    have = Counter((r.level, r.seed) for r in rollouts)
    if set(have) != conds or set(have.values()) != {3}:
        print(f"WARNING: {sets[0]} does not match the batch as 3 repeats per condition")


def prove_target(cfg: TrayConfig, jig: JigConfig, rollouts: list[Rollout]) -> None:
    """Proof (a): the jig target of every episode is inside table B's top."""
    for level, seed in sorted({(r.level, r.seed) for r in rollouts}):
        sample = sample_jig_episode(cfg, jig, level, seed)
        geo = scene_geometry_with_gap(cfg, sample.table_gap)
        t = sample.target_pose
        if not inside_top(cfg, geo, t.x, t.y) or not jig_on_table(cfg, jig, sample.table_gap):
            raise SystemExit(f"PROOF (a) FAILED: jig target off table B, level {level} seed {seed}")
    print("proof (a) ok: jig target inside table B's top and jig_on_table, every episode")


def git_sha() -> str:
    root = Path(__file__).resolve().parent
    return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("batch", type=Path)
    ap.add_argument("--index", type=Path, help="videos.json of the batch (console ids)")
    ap.add_argument("--compare-default", action="store_true")
    ap.add_argument("--json", type=Path, dest="json_out", help="write rows (needs --index)")
    args = ap.parse_args()
    if args.json_out and not args.index:
        ap.error("--json needs --index")

    cfg, jig = TrayConfig.load(), JigConfig.load()
    rollouts = load_rollouts(args.batch)
    ids = index_ids(rollouts, args.index) if args.index else {}
    check_conditions(args.batch, rollouts)
    prove_target(cfg, jig, rollouts)

    default_geo = scene_geometry(cfg)
    res: dict[Key, Verdict] = {}
    res_default: dict[Key, Verdict] = {}
    for r in rollouts:
        gap = sample_jig_episode(cfg, jig, r.level, r.seed).table_gap
        geo = scene_geometry_with_gap(cfg, gap)
        res[r.key] = on_table_b(cfg, jig, geo, r.row["tray_pos"], r.row["tray_quat"])
        res_default[r.key] = on_table_b(
            cfg, jig, default_geo, r.row["tray_pos"], r.row["tray_quat"]
        )

    wins = [r for r in rollouts if r.row["success"]]
    bad = [r for r in wins if not res[r.key].on_b]
    if bad:
        raise SystemExit(
            f"PROOF (b) FAILED: {len(bad)} successes not on B (jig rule): {bad[0].row}"
        )
    print("proof (b) ok: every success is on B under the jig rule")

    def ident(r: Rollout) -> str:
        return f"i={ids.get(r.key, '-')} L{r.level} seed={r.seed} rep={r.repeat}"

    guide_top = max(float(b.corners()[:, 2].max()) for b in guide_boxes(cfg, jig))
    dzs = [res[r.key].dz * 100 for r in wins]
    print(f"batch {args.batch}  n={len(rollouts)}  tilt_max_deg={cfg.tilt_max_deg}")
    print(rule_text(jig))
    print(f"tallest guide corner above the table top: {guide_top * 100:.2f} cm")
    print(f"successes: z - table_top_z min {min(dzs):.2f} cm, max {max(dzs):.2f} cm")
    print("successes the 3 cm rule excludes:")
    for r in wins:
        if not res[r.key].on_b_3cm:
            print(f"  {ident(r)} height {res[r.key].dz * 100:.2f} cm tilt {res[r.key].tilt:.1f}")

    totals: dict[str, dict[str, int]] = {}
    total_labels: Counter[str] = Counter()
    for rep in (0, 1, 2):
        mine = [r for r in rollouts if r.repeat == rep]
        on_b = sum(res[r.key].on_b for r in mine)
        flat = sum(res[r.key].flat for r in mine)
        old = sum(res[r.key].on_b_3cm for r in mine)
        totals[str(rep)] = {"on_b": on_b, "flat": flat, "onb_3cm": old, "n": len(mine)}
        labels = Counter(r.label for r in mine if res[r.key].on_b)
        total_labels += labels
        print(
            f"repeat {rep}: on B {on_b}/{len(mine)}, flat {flat}/{len(mine)}, "
            f"3 cm rule on B {old}/{len(mine)}"
        )
        print(f"  labels of rollouts on B: {dict(labels)}")
    print(f"labels of rollouts on B, all repeats: {dict(total_labels)}")

    print("resting on the guides (on B under the jig rule, not under the 3 cm rule):")
    for r in rollouts:
        v = res[r.key]
        if v.on_b and not v.on_b_3cm:
            print(f"  {ident(r)} {r.label} height {v.dz * 100:.2f} cm tilt {v.tilt:.1f}")
    print("rollouts NOT on B (jig rule):")
    for r in rollouts:
        v = res[r.key]
        if not v.on_b:
            x, y, _ = r.row["tray_pos"]
            print(
                f"  {ident(r)} {r.label} x={x:.3f} y={y:.3f} "
                f"height {v.dz * 100:.2f} cm tilt {v.tilt:.1f}"
            )

    if args.compare_default:
        print(f"default geometry (corridor {cfg.corridor}), jig rule, per repeat:")
        for rep in (0, 1, 2):
            mine = [r for r in rollouts if r.repeat == rep]
            print(
                f"  repeat {rep}: on B {sum(res_default[r.key].on_b for r in mine)}/{len(mine)}, "
                f"flat {sum(res_default[r.key].flat for r in mine)}/{len(mine)}"
            )
        diff = [
            r
            for r in rollouts
            if (res[r.key].on_b, res[r.key].flat)
            != (res_default[r.key].on_b, res_default[r.key].flat)
        ]
        print(f"rollouts whose on_b or flat differs from the default geometry: {len(diff)}")
        for r in diff:
            a, d = res[r.key], res_default[r.key]
            print(f"  {ident(r)} {r.label} episode={(a.on_b, a.flat)} default={(d.on_b, d.flat)}")

    if args.json_out:
        rows = [
            {
                "i": ids[r.key],
                "level": r.level,
                "seed": r.seed,
                "repeat": r.repeat,
                "on_b": res[r.key].on_b,
                "flat": res[r.key].flat,
            }
            for r in rollouts
        ]
        rows.sort(key=lambda row: int(row["i"]))
        h = round(jig.height * 100, 2)
        tol = round(Z_TOL * 100, 2)
        doc = {
            "rule": rule_text(jig),
            "script": SCRIPT,
            "git_sha": git_sha(),
            "geometry": (
                "jig scene: table top or resting on the guides "
                f"(-{tol:g} cm \u2264 underside above the top \u2264 "
                f"guide height {h:g} cm + {tol:g} cm); "
                "not like-for-like with round 1's onb.py 3 cm rule"
            ),
            "flat_rule": (
                f"onb.py's rule: on B and tilt < {cfg.tilt_max_deg:g} deg; "
                "not jig.md's flat (tilt <= 2 deg, height < 5 mm)"
            ),
            "rows": rows,
            "totals": totals,
        }
        args.json_out.write_text(json.dumps(doc, indent=1) + "\n")
        print(f"wrote {args.json_out}", file=sys.stderr)


if __name__ == "__main__":
    main()
