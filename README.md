# Humanoid Data Flywheel

**Cost-Aware `Failure → Data` Closed-Loop System for Whole-Body Humanoid Manipulation**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![uv Workspace](https://img.shields.io/badge/uv-10--package%20monorepo-DE5FE9?logo=astral&logoColor=white)](pyproject.toml)
[![VLA Policy](https://img.shields.io/badge/model-%CE%A8%E2%82%80%20(2.5B%20VLA)-0F766E)](docs/spec-v10-failure-to-data.md)
[![Simulator](https://img.shields.io/badge/sim-SIMPLE%20%2F%20MuJoCo%20(Unitree%20G1)-EA580C)](docs/g0/env-simple.md)
[![Type Checked](https://img.shields.io/badge/mypy-strict-2563EB)](pyproject.toml)
[![Architecture](https://img.shields.io/badge/import--linter-4%20contracts-16A34A)](pyproject.toml)

[Overview](#overview) • [Empirical Highlights](#empirical-highlights) • [System Architecture](#system-architecture) • [Failure → Data Loop](#the-12-step-failure--data-loop) • [Monorepo Layout](#monorepo-architecture--packages) • [Flywheel Console](#flywheel-console) • [Quickstart](#quickstart--quality-gates) • [Documentation](#documentation-map)

---

## Overview

Fine-tuning generalist Vision-Language-Action (VLA) models for whole-body humanoid loco-manipulation typically suffers from two failure modes: **blindly scaling teleoperation** when an underlying controller or calibration bug is actually at fault, or **uniformly generating synthetic trajectories** across regions the policy has already mastered.

**Humanoid Data Flywheel** (built for the *DENSO Factory Hacks* humanoid robotics challenge) turns post-training into a **disciplined, cost-accounted engineering loop** around **Ψ₀** (2.5B VLA) on the **Unitree G1** humanoid in **SIMPLE / MuJoCo**:

- **System-First Diagnostics (0 Compute Units Wasted):** Before collecting or generating a single trajectory, automated trace analyzers verify signal completeness, decoupled whole-body controller tracking ($\tau_{\text{track}}$), inference cycle latency ($\tau_{\text{lat}}$), camera-state synchronization ($\tau_{\text{sync}}$), and camera intrinsics/extrinsics against cryptographic reference pins.
- **12-Step `Failure → Data` Closed Loop:** Closed-loop rollouts are graded by deterministic step predicates, clustered by `(failed_step, failure_mode, randomization_level)`, diagnosed into root causes, and mapped to targeted data interventions ranked by expected gain per real compute/human cost ($g/c$).
- **Unified 6-Tier Multi-Source Data Pipeline:** Ingests **human egocentric video** (with mandatory identity-masking gates), **human/virtual teleoperation**, and **synthetic trajectories** (*S1* scripted whole-body planner + *S2* MimicGen-style segment multiplication) into validated **LeRobot v2.1 / v3** releases.
- **Two-Layer QA/QC (Deterministic + Citation-Grounded Agent):** Pairs kinematic/action-replay/log detectors with an LLM QA/QC agent that emits structured `AgentReport` artifacts—verified against sealed planted-defect benchmarks with zero answer-key leakage.
- **Reproducible File-First Core & Observability Console:** Immutable JSONL/Parquet artifacts, SHA-256 frozen `RunPlan` locks, append-only compute ledgers, sealed holdout vaults, and a Dockerized **Flywheel Console** with quote-verified analytical chat.

---

## Empirical Highlights

All experiments run on **Unitree G1** under **SIMPLE** (`--sim-mode=mujoco`) with **Ψ₀**:
- **System-2:** `Qwen3-VL-2B-Instruct` pretrained on ~829h of EgoDex + Humanoid Everyday (frozen during Stage 3).
- **System-1:** ~500M-parameter MM-DiT flow-matching action expert predicting 30-step whole-body action chunks with real-time chunking (RTC).
- **System-0:** Decoupled Whole-Body Controller (`g1_sonic` / `SonicLocoManipEnv`).

### 1. Whole-Body Bimanual Tray Transfer (`Failure → Data` Rounds)

The robot must approach Table A, bimanually grasp a component tray carrying **6 loose industrial parts**, lift, walk across the aisle, place the tray within **`≤ 5 cm` position and `≤ 10°` yaw tolerance** on Table B, release both hands, and remain standing without dropping any part (`90 s` sim timeout).

| Round / Run | Scene & Intervention | Evaluation Protocol | Overall Success | Key Breakdown & Findings |
| :--- | :--- | :--- | :--- | :--- |
| **Round 1** ([tray.md](docs/he/tray.md)) | Unassisted flat target zone; baseline + targeted synthetic *S1* / *S2* cuts | Pre-registered dev & eval splits (`Scorer v1`) | Diagnostic baseline | Robots reliably reached Table B (`50/60` in `C_70`), but precision placement bottlenecked overall success (median placement error **`7.5 cm`** vs. `5 cm` tolerance; flat visual target occluded by the carried tray). |
| **Round 2 · Run M** ([tray-jig.md](docs/he/tray-jig.md)) | Physical chamfered guide jig (`jig2`, `6 mm` clearance, `4.2 cm` lead-in) + **`1,037` episodes** (`948,639` frames, filtered to `≤ 3 cm / ≤ 5°`) enriched with targeted `place`-phase cuts; `100k` steps on L4 GPU (`56.15 CU`) | `60` unseen conditions (`30` Level 1 + `30` Level 2) × `3` trials = **`180` rollouts** (`Scorer v2`, pre-registered SHA-256 rules) | **75.6%** (`136 / 180`)<br>95% CI: `[70.0%, 81.1%]` | • **Level 1 (pose variation):** **85.6%** (`77/90`, CI `[78.9%, 92.2%]` — passes 70% CI lower-bound gate)<br>• **Level 2 (+ table gap, spawn, lighting, mass):** **65.6%** (`59/90`, CI `[55.6%, 75.6%]`)<br>• **`place` step pass rate:** **89.4%** (`161/180`, CI `[85.0%, 93.9%]`)<br>• **Median successful placement error:** **`1.6 cm` / `1.1°`** |

### 2. Sealed Planted-Defect QA/QC Benchmark ([defect-bench.md](docs/g0/defect-bench.md))

To ensure QA automation is trustworthy before gating training releases, both deterministic code checks and the QA/QC Agent were evaluated on paired defective and clean copies with cryptographically sealed `DefectManifest` answer keys:

- **Planted Defect Recall:** **30 / 30 (100%)** across dataset corruptions, training anomalies (`T1–T8`), and RTC inference faults (`R1–R2`).
- **Clean Control Specificity:** **0 false alarms** across **40** clean control jobs.
- **Anti-Leakage Enforcement:** Static and runtime barriers (`test_bench_barrier.py`, `AnswerLeak` guard) guarantee `DefectManifest` cannot be imported or read until both layers finalize predictions.

> **Methodological Caveat:** Simulation benchmarks above reflect single-seed Ψ₀ fine-tuning runs in MuJoCo (`EGL` rendering is non-bit-deterministic across rollouts) and have not yet been deployed on physical hardware. Evaluation rules and confidence-interval bootstrap seeds are hash-pinned in each `RunPlan` lockfile prior to training.

---

## System Architecture

The codebase is organized as a **strictly layered Python monorepo** where domain logic is completely decoupled from heavy ML/simulation runtimes (`torch`, `mujoco`, `isaacsim`, `lerobot`). Four `import-linter` contracts in [pyproject.toml](pyproject.toml) enforce these boundaries on every CI run:

```mermaid
flowchart TB
    subgraph UI["Interfaces & Observability"]
        CLI["flywheel-cli (fw)"]
        CON["flywheel-console (Read-Locked UI + Audited Chat)"]
    end

    subgraph LANES["Three Isolated Domain Lanes (CPU-Testable, Zero Cross-Imports)"]
        DATA["flywheel-data<br/>6-Tier Ingest → QA → Release → LeRobot Export"]
        EVAL["flywheel-eval<br/>Step Scorer · Causal Diagnosis · Agent QA/QC"]
        LOOP["flywheel-loop<br/>RunPlan · Cost Ledger · g/c Planner · Holdout Gate"]
    end

    subgraph KERNEL["Core Kernel (Pure Python + Pydantic + DuckDB Views)"]
        CTR["flywheel-contracts (Versioned Schemas & 6 Protocols)"]
        STR["flywheel-store (Immutable Artifacts & Catalog)"]
        TST["flywheel-testkit (Deterministic CPU Fakes & Fixtures)"]
    end

    subgraph ADAPTERS["Out-of-Process / Runtime Adapters"]
        SIM["flywheel-simple (Unitree G1 · MuJoCo · S1/S2 Generators)"]
        PSI["flywheel-psi0 (Ψ₀ Stage 1/3 Train · Seeded RTC Server · Colab)"]
    end

    CLI --> DATA & EVAL & LOOP & SIM & PSI & CON
    CON -.->|"Reads indexed JSON/Parquet only"| STR
    DATA & EVAL & LOOP --> CTR & STR
    SIM & PSI --> CTR
```

### Enforced Architectural Invariants ([03-architecture.md](docs/product/03-architecture.md))

1. **Zero Runtime Leakage into Core:** `flywheel.contracts`, `flywheel.store`, `flywheel.testkit`, and the three lanes (`data`, `eval`, `loop`) are forbidden from importing `torch`, `mujoco`, `lerobot`, `isaacsim`, `flywheel_simple`, or `flywheel_psi0`. Every lane runs end-to-end on CPU using `flywheel-testkit` fakes.
2. **Schema-Mediated Lane Isolation:** `flywheel.data`, `flywheel.eval`, and `flywheel.loop` never import one another. Cross-lane handoffs occur exclusively via hash-verified artifacts (`Episode`, `QAReport`, `ReleaseManifest`, `RolloutOutcome`, `Score`, `Cluster`, `EvidenceCard`, `Decision`, `LedgerEntry`).
3. **First-Class Cost Accounting:** Every job emits append-only `LedgerEntry` records. Pre-run `estimated` cost and post-run `measured` cost are stored as distinct linked records—never overwritten.
4. **Sealed Holdout & Data Governance:** Holdout conditions live in `vault/`, accessible solely to the `gate` module once per checkpoint. Non-public datasets (`internal` / `restricted`) are blocked at the transport layer from reaching external hosted APIs, and raw egocentric videos cannot pass `deid_blocks_annotate` prior to face masking (except SHA-256-pinned public EgoDex samples).

---

## The 12-Step `Failure → Data` Loop

```mermaid
flowchart LR
    S1["1–2. Rollout & Step Scoring<br/>(7 measurable predicates)"] --> S3["3. Failure Clustering<br/>(step k, mode, level)"]
    S3 --> S4["4. System Checks (0 CU)<br/>(WBC track, latency, sync, cam)"]
    S4 -->|"System Bug"| FIX["Emit RepairTicket<br/>(Block Data Spend)"]
    S4 -->|"System Clean"| S5["5–8. Feasibility & Coverage<br/>(Planner check + kNN distance)"]
    S5 --> S9["9. Cluster Diagnosis<br/>(Majority root-cause vote)"]
    S9 --> S10["10–11. Budgeted Selection<br/>(Rank interventions by g / c)"]
    S10 --> S12["12. Acquire → 6-Tier QA →<br/>Fine-Tune Ψ₀ → Paired Gate"]
```

### Unified 6-Tier Data Pipeline (`flywheel-data`)

All three modalities—**Human Egocentric**, **Robot Teleoperation**, and **Synthetic (*S1* Planner / *S2* Trajectory Multiplication)**—flow through the same six stages ([data-pipeline.md](docs/g0/data-pipeline.md)):

| Tier | Responsibility | Key Guarantees |
| :--- | :--- | :--- |
| **1. Ingest** | Raw capture registration, SHA-256 hashing, license & `data_class` tagging | Provenance pinned in `Source` |
| **2. Normalize** | Resampling to control rate (`50 Hz`), frame transforms, `ActionLayout` mapping | Kinematic & layout consistency |
| **3. Annotate** | Identity masking (`deid`), 7-step task segmentation, language instructions | Raw human faces blocked from downstream stages |
| **4. QA** | 7 statistical/kinematic checks + closed-loop MuJoCo action replay + Agent QA/QC | Planted-defect copies (`benchmark_copy_id`) blocked from release |
| **5. Release** | Frozen immutable `ReleaseManifest`, split-leakage & near-duplicate guards | Deterministic `release_hash` |
| **6. Export** | **LeRobot v2.1** (mandatory for Ψ₀ Stage 3) & **v3**, `stats_psi0.json`, Stage 1 HDF5 | Loader contract tests verify exact compatibility |

---

## Monorepo Architecture & Packages

```text
denso-challenge/
├── packages/
│   ├── flywheel-contracts/   # Pydantic v2 artifact schemas, JSON schemas & 6 runtime Protocols
│   ├── flywheel-store/       # Content-addressed artifact store, append-only JSONL & DuckDB views
│   ├── flywheel-testkit/     # Deterministic CPU fake adapters, fixtures & contract test suites
│   ├── flywheel-data/        # 6-tier pipeline, egocentric de-id/pose, defect injector & LeRobot exporters
│   ├── flywheel-eval/        # Step-predicate scorer, system/train/stage diagnosis & Agent QA/QC + bench
│   ├── flywheel-loop/        # Frozen RunPlans, async runner, g/c decision engine, ledger & holdout gate
│   ├── flywheel-simple/      # Unitree G1 MuJoCo adapter, tray/jig scenes, S1 planner & S2 generator
│   ├── flywheel-psi0/        # Ψ₀ Stage 1/3 training orchestration, seeded RTC server & Colab tooling
│   ├── flywheel-cli/         # Unified Typer CLI (`fw`) wiring lanes and runtime adapters
│   └── flywheel-console/     # Local web observability console & citation-audited analysis chat
├── configs/                  # Model recipes (psi0-stage1..3), frozen RunPlans, scorer & Agent QA rules
├── docker/                   # Reproducible containers for Flywheel Console and seeded Ψ₀ server
├── scripts/                  # Simulation/training launchers, Colab CU watchdogs & repo CI guards
├── tests/                    # Cross-package E2E loop tests, protocol seam tests & repo guards
└── docs/                     # Full engineering specs, ADRs, experiment reports & cost ledgers (VI)
```

---

## Flywheel Console

`flywheel-console` ([packages/flywheel-console/README.md](packages/flywheel-console/README.md)) provides a lightweight, read-locked web interface (`127.0.0.1:4178`) over `fwdata/` to inspect task progression, per-step failure ladders, dataset cards, rollout videos, QA/QC defect benchmarks, and compute ledgers.

### Hallucination-Free Analytical Chat
Unlike generic RAG chatbots, the Console's analysis assistant answers exclusively via structured index-reading tools (`results`, `failure_clusters`, `loss_curves`, `cost_ledger`, `catalog`, and `method_notes`):
- Every methodological note in [`seed/methods.yaml`](packages/flywheel-console/src/flywheel/console/seed/methods.yaml) and [`seed/cited.yaml`](packages/flywheel-console/src/flywheel/console/seed/cited.yaml) cites a repository document and one or more **verbatim quotes**.
- During `fw console index`, the indexer verifies that every quote exists character-for-character in its source document and every number in a summary appears in its backing quote—failing the build on any mismatch.

### Run via Docker Compose (Recommended)

```bash
# Build and launch the read-locked console on http://127.0.0.1:4178
PORT=4178 FW_DATA=$PWD/fwdata FW_ENV_FILE=$PWD/.env FW_UID=$(id -u) FW_GID=$(id -g) \
  docker compose -f docker/console/compose.yaml up -d --build --force-recreate

# Rebuild the console index after fwdata/ or docs/ updates
docker compose -f docker/console/compose.yaml run --rm console fw console index
```

### Run Directly via `uv`

```bash
uv run fw console index
uv run fw console serve --lock --chat
```

---

## Quickstart & Quality Gates

### Prerequisites
- **Python 3.10+** and [**uv**](https://docs.astral.sh/uv/) (`0.13+`).
- All core, lane, CLI, and console tests run on **CPU only** without requiring a GPU, MuJoCo robot assets, or Isaac Sim (GPU/simulator tests are isolated behind `-m "gpu or sim"` markers).

### Setup & Full CI Verification

```bash
# 1. Install locked workspace dependencies
uv sync --locked

# 2. Verify CLI entrypoint
uv run fw --version

# 3. Lint & formatting checks
uv run ruff check

# 4. Strict static type checking across all 10 workspace packages
uv run mypy \
  -p flywheel.contracts -p flywheel.store -p flywheel.testkit \
  -p flywheel.cli -p flywheel.data -p flywheel.eval \
  -p flywheel.loop -p flywheel.console \
  -p flywheel_simple -p flywheel_psi0

# 5. Run unit & CPU end-to-end test suites
uv run pytest

# 6. Enforce architectural import boundaries
uv run lint-imports

# 7. Verify all internal Markdown links across docs/
python3 scripts/repo/check_links.py
```

---

## Documentation Map

Detailed specifications, architectural decision records (ADRs), mathematical formulations, and empirical runbooks are maintained in `docs/` (written in Vietnamese):

| Document / Directory | Scope |
| :--- | :--- |
| [docs/spec-v10-failure-to-data.md](docs/spec-v10-failure-to-data.md) | **Master Specification (v10.6):** Hypotheses (`HS`, `HTa`, `HTb`, `HD`, `HE`), 12-step `Failure → Data` algorithm, controlled experimental design & cost model |
| [docs/product/03-architecture.md](docs/product/03-architecture.md) | **System Architecture:** 12 core entities, 6 adapter Protocols, L0-lite invariants, DuckDB/Parquet layout & ADRs |
| [docs/product/09-data-flows.md](docs/product/09-data-flows.md) | End-to-end artifact data flows across ingestion, training, closed-loop evaluation, and round decisions |
| [docs/he/tray-jig.md](docs/he/tray-jig.md) | **Round 2 (`jig2`) Report & Pre-Registered Rules:** Run M recipe, 180-rollout Scorer v2 results, placement error distributions & Colab L4 ledger |
| [docs/he/tray.md](docs/he/tray.md) | **Round 1 Tray Transfer Report:** Baseline runs, step-level bottleneck diagnosis, synthetic *S1*/*S2* cuts & controlled comparisons |
| [docs/he/he-1.md](docs/he/he-1.md) & [docs/he/stage1.md](docs/he/stage1.md) | **Egocentric Prior (`HE-1`) & Stage 1 Experiments:** Two-table benchmark reproduction and egocentric VLM pretraining probes |
| [docs/g0/tray/README.md](docs/g0/tray/README.md) | **Tray Task Engineering Runbooks:** Decoupled WBC scripted planner, *S1*/*S2* generators, `jig2` CAD geometry & `Scorer v2` predicates |
| [docs/g0/defect-bench.md](docs/g0/defect-bench.md) & [docs/g0/agent-qa.md](docs/g0/agent-qa.md) | **Agent QA/QC & Planted-Defect Benchmark:** Sealed manifest protocol, precision/recall accounting & local/hosted LLM routing |
| [docs/console/ui-spec.md](docs/console/ui-spec.md) & [docs/console/api-contract.md](docs/console/api-contract.md) | **Flywheel Console Specs:** UI information architecture and HTTP/JSON API contracts |
| [docs/superpowers/specs/](docs/superpowers/specs) | Deep-dive technical design specs (G1 + Ψ₀ pipeline, tray transfer task, Console one-site architecture, deep analysis chat) |
| [docs/challenge/README.md](docs/challenge/README.md) | Original DENSO Factory Hacks challenge brief and 3-tier quantitative evaluation criteria |
