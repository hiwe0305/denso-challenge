# Humanoid Data Flywheel

Đề xuất của đội ilovephysicalintelligence cho thử thách H1 của DENSO Factory Hacks: huấn luyện humanoid nhanh, chính xác, ít công. Recipe là **Ψ₀ + SIMPLE / G1**: fine-tune Ψ₀ trên dữ liệu sinh trong mô phỏng và dữ liệu của người, rồi dùng thuật toán **Failure → Data** để chọn dữ liệu cần bổ sung sau mỗi lỗi, có đối chứng chất lượng và chi phí.

Mọi thí nghiệm chạy trên **Unitree G1 trong SIMPLE** (MuJoCo). Có hai task: task hai bàn của paper Ψ₀ (tái tạo kết quả của tác giả, thí nghiệm HE-1) và **task bê khay** (từ DA-32, task của vòng Failure → Data). Hệ thống có ba loại dữ liệu: egocentric của người, teleop, synthetic; cả ba qua cùng pipeline về định dạng LeRobot của Ψ₀. Agent QA/QC đọc báo cáo dataset, log và output từng stage.

## Trạng thái (1/12/2026)

- **Đã nộp bài ngày 29/11/2026:** deck, video demo và kịch bản. Demo nội bộ ngày 17/11/2026 trình bày trên **Flywheel Console** (`packages/flywheel-console`).
- **Hai vòng Failure → Data trên task bê khay.**
  - Vòng 1 (DA-34) chạy trên cảnh cũ; số đo ở [docs/he/tray.md](docs/he/tray.md).
  - Vòng 2 chạy trên cảnh đồ gá `jig2` (DA-41, DA-46). Run M (DA-48) được train trên dữ liệu đặt khay, rồi eval theo DA-47: 136/180 lượt thành công (75,6 %), chấm bằng bộ chấm bản 2. Số đo và luật đọc ở [docs/he/tray-jig.md](docs/he/tray-jig.md).
- **Mọi số đo là sơ bộ:** chạy trong sim, một seed train. Chưa chạy trên robot thật.
- **Console** chạy bằng Docker. Chat phân tích trả lời từ index của console; câu hỏi về cách làm (phương pháp, recipe, eval, pipeline dữ liệu) lấy từ ghi chú trích tài liệu trong repo, có nguồn.

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| [docs/spec-v10-failure-to-data.md](docs/spec-v10-failure-to-data.md) | Đặc tả hiện hành (v10.6): giả thuyết HS, HTa, HTb, HD, HE, thuật toán Failure → Data 12 bước, PoC có đối chứng, sổ chi phí, glossary |
| [docs/superpowers/specs/](docs/superpowers/specs) | Design: [27/10/2026](docs/superpowers/specs/2026-10-27-g1-psi0-demo-design.md) (G1 + Ψ₀, pipeline dữ liệu, HE, Agent QA/QC), [28/10/2026](docs/superpowers/specs/2026-10-28-tray-transfer-he-design.md) (task bê khay), [11/11](docs/superpowers/specs/2026-11-11-flywheel-console-design.md) và [15/11/2026](docs/superpowers/specs/2026-11-15-console-one-site-design.md) (Flywheel Console) |
| [docs/he/](docs/he/tray.md) | Thí nghiệm và số đo: task khay cảnh cũ ([tray.md](docs/he/tray.md)) và cảnh đồ gá ([tray-jig.md](docs/he/tray-jig.md)), HE-1, stage 1, chẩn đoán task hai bàn |
| [docs/g0/](docs/g0/README.md) | Runbook và ghi chép kỹ thuật: SIMPLE, Ψ₀, dữ liệu, Agent QA/QC, sổ chi phí theo story; task khay ở [docs/g0/tray/](docs/g0/tray/README.md) (planner, S1, S2, đồ gá, bộ chấm bản 2) |
| [docs/console/](docs/console/ui-spec.md) | Đặc tả giao diện và hợp đồng API của Flywheel Console |
| [docs/demo/](docs/demo) | Kịch bản video (viết lại 29/11/2026 quanh run M), script thuyết trình, checklist quay |
| [docs/product/](docs/product/README.md) | Hồ sơ sản phẩm theo BMAD: brief, PRD, kiến trúc lõi flywheel, kế hoạch chia việc, kiểm soát theo ngày, story |
| [packages/](packages) | Mã: nhân `flywheel-contracts`, `flywheel-store`, `flywheel-testkit`; ba làn `flywheel-data`, `flywheel-eval`, `flywheel-loop`; adapter `flywheel-simple`, `flywheel-psi0`; CLI `flywheel-cli` (lệnh `fw`); `flywheel-console`. Luật import ở [03](docs/product/03-architecture.md) |
| [configs/](configs) | Cấu hình: recipe model (`models/`), RunPlan (`runplans/`), dữ liệu, embodiment, eval, loop, sim, chia tập |
| [docker/](docker) | Image của console (`docker/console/`) và của server Ψ₀ (`docker/psi0/`) |
| [scripts/](scripts) | `repo/`: `check_links.py`, `progress.py`, `pr_guard.py` (workflow `pr-guard`), `daily_report.py`, `setup_labels.sh`. `console/`: `console-demo.sh`, `chat_suite.py` (bộ kịch bản chat). Thêm `colab/`, `g0/`, `he/` cho job và thí nghiệm |
| [RULE.md](RULE.md) | **Đọc đầu tiên nếu bạn là thành viên đội:** công việc của từng người, một ngày làm việc, cách làm một story, rule R1–R10, điều không được phá, hỏi ai |
| [CLAUDE.md](CLAUDE.md) | Quy tắc chung cho mọi phiên Claude Code và cho người: đọc gì trước, phạm vi file, quy ước nhánh và commit, bất biến kiến trúc. Có thêm [docs/CLAUDE.md](docs/CLAUDE.md) |
| [docs/challenge/](docs/challenge/README.md) | Đề bài của BTC, kèm tiêu chí 3 cấp |
| [docs/references/](docs/references/README.md) | Nguồn nghiên cứu; PDF giữ cục bộ, không commit |

## Mở Flywheel Console

### Bằng Docker (cách đang dùng cho bản live)

Chạy từ gốc repo. Lệnh build image, dựng lại container và mở server ở `http://127.0.0.1:4178`:

```bash
PORT=4178 FW_DATA=$PWD/fwdata FW_ENV_FILE=$PWD/.env FW_UID=$(id -u) FW_GID=$(id -g) docker compose -f docker/console/compose.yaml up -d --build --force-recreate
```

- Từ một worktree, trỏ `FW_DATA` và `FW_ENV_FILE` về checkout chính.
- Container không tự chạy lại sau khi khởi động lại máy; chạy lại lệnh trên.
- Đổi model chat (`CKEY_*` trong `.env`) cũng cần `--force-recreate`, vì `.env` chỉ được đọc lúc tạo container.

Dựng lại index sau khi dữ liệu hoặc `docs/` đổi:

```bash
docker compose -f docker/console/compose.yaml run --rm console fw console index
```

Biến, giới hạn và cách xem log ở [README của console](packages/flywheel-console/README.md#chạy-bằng-docker).

### Chạy trực tiếp

```bash
uv run fw console index
uv run fw console serve --lock --chat
```

- Console đọc `fwdata/`, hoặc thư mục trong `FW_ROOT`.
- `--lock` từ chối mọi việc ghi.
- `--chat` bật chat; chat hosted cần `CKEY_*` trong `.env`.

Cách dùng và giới hạn ở [design 15/11/2026](docs/superpowers/specs/2026-11-15-console-one-site-design.md) và [kịch bản video](docs/demo/2026-11-17-kich-ban-video.md).

### Chat

- Chat chỉ trả lời từ các tool đọc index: kết quả, lỗi, loss, chi phí, catalog và ghi chú cách làm.
- Ghi chú cách làm nằm trong `packages/flywheel-console/src/flywheel/console/seed/methods.yaml`. Mỗi dòng trích nguyên văn một file trong `docs/` hoặc `CLAUDE.md`. `fw console index` dừng nếu câu trích không có trong nguồn, nếu số không có trong câu trích, hoặc nếu nhắc run bị giữ kết quả.
- Bộ kịch bản chat chạy offline bằng `uv run python scripts/console/chat_suite.py replay`. Chạy live thì theo [README của bộ kịch bản](packages/flywheel-console/tests/chat/suite/README.md), luôn trên một server thử, không dùng cổng 4178.

## Hồ sơ cũ

Hồ sơ của các thiết kế trước Pitch v10 (idea v3/v3.1 với FluxVLA / GR00T N1.5 / GR1, docs 01–14, kế hoạch skill-a1, các bản review, code reference MuJoCo, website đầy đủ) đã được gỡ khỏi thư mục làm việc và giữ trong tag git `archive/v3`.

```bash
git show archive/v3:IDEA.md
```

Lệnh trên in một file cũ ra màn hình. Muốn lấy lại cả thư mục, dùng `git checkout archive/v3 -- <đường dẫn>`.

Ngày 19/11/2026 gỡ thêm website trình bày cũ (`website/`, sửa lần cuối 29/10/2026), workflow đăng GitHub Pages và báo cáo ngày, hai deck trong `deliverables/`. Lấy lại từ commit cha của commit gỡ: `git log --diff-filter=D -- website/` cho biết commit đó.

## Thiết lập và kiểm tra workspace

```bash
uv sync --locked
uv run fw --version
uv run ruff check
uv run mypy -p flywheel.contracts -p flywheel.store -p flywheel.testkit -p flywheel.cli -p flywheel.data -p flywheel.eval -p flywheel.loop -p flywheel.console -p flywheel_simple -p flywheel_psi0
uv run pytest
uv run lint-imports
python scripts/repo/check_links.py
```

- CI (`core-ci`) chạy các lệnh trên với Python 3.10. Môi trường Python 3.12 có thể báo lỗi stub numpy không liên quan; khi đó chạy mypy trong một venv 3.10.
- Các test cần GPU hoặc simulator được bỏ qua mặc định.
- Cài thêm công cụ HD bằng `uv sync --all-packages --all-extras`.

Trước khi mở PR:

```bash
python3 scripts/repo/pr_guard.py --base origin/master --head HEAD --branch "$(git branch --show-current)"
```
