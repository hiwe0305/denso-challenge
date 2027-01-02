# DA-57 · Core 2: adapter FluxVLA, train SmolVLA trên tập của run M

## Trạng thái

| Trường | Giá trị |
|---|---|
| Trạng thái | Nháp 31/12/2026, chờ Hiếu duyệt |
| Người làm | Hiếu, cùng Claude |
| Làn | Ngoài ba làn: adapter mới `packages/flywheel-fluxvla`; không sửa nhân hay làn |
| Nguồn yêu cầu | Hiếu, 31/12/2026: phát triển chắc từng core trước. Core 2 là FluxVLA Engine |
| Nhãn | [Adapter] · `area:adapter` · `area:train` · `area:eval` |
| Sprint | Sau vòng chung kết; Hiếu chốt lịch |
| Ước lượng | Cần ước lượng lại trước khi bắt đầu: số cũ (20 giờ phần mã) so với các story do người làm, còn story này làm cùng Claude. Giờ GPU chưa ước lượng: lấy từ tốc độ đo ở nhiệm vụ 5 |
| Phụ thuộc | PR khung package (nhiệm vụ 2). Eval cần môi trường SIMPLE trên một máy có GPU |

## Story

Là người chọn policy cho task thật sau này, tôi muốn train và chấm một model khác Ψ₀ qua FluxVLA trên đúng tập dữ liệu và đúng bộ đề của run M, để biết đường FluxVLA chạy được từ đầu tới cuối và có một con số so được với Ψ₀.

Story xong khi **có kết quả đo hợp lệ**, kể cả khi SmolVLA kém Ψ₀.

## Hiện trạng

Đọc mã FluxVLA ở commit `16036a585256bae6e3472fbe53bab5dafab54f89` (30/12/2026), **chưa chạy**. Số của tập run M đọc từ `stats_psi0.json` và `info.json` của tập đó.

| Điều đã kiểm | Hệ quả |
|---|---|
| Mã FluxVLA là Apache-2.0. `lerobot/smolvla_base` và `SmolVLM2-500M-Video-Instruct` ghi Apache-2.0 trên Hugging Face (31/12/2026) | Bắt đầu bằng SmolVLA. Trọng số GR00T N1.5 là phi thương mại nên không dùng |
| FluxVLA không có Ψ₀ và không có cấu hình G1 | Ψ₀ vẫn chạy bằng `flywheel-psi0`; hai adapter song song |
| SmolVLA nhận tối đa **32** chiều state và 32 chiều action; G1 có 32 state và **36** action | Đưa thẳng 36 chiều vào thì các lớp chiếu action khác cỡ, và FluxVLA **bỏ qua trọng số khác cỡ, chỉ ghi log** |
| Trên tập run M đúng **6 chiều action là hằng số**: 0 và 7 (gốc ngón cái), 28–30 (hông) bằng 0; 31 (chiều cao thân) bằng 0,74 m | Bỏ 6 chiều này còn 30, vừa với SmolVLA; khi chạy thì trả lại đúng hằng số |
| `ParquetDataset` mặc định `action_key='observation.state'` và `window_start_idx=1`, tức lấy state khung sau làm action | Phải đặt `action_key='action'`, `window_start_idx=0`. Quên thì train vẫn chạy nhưng học sai đích |
| `WANDB_MODE` mặc định là `online`; `scripts/eval.py` có đường gửi báo cáo tới Feishu khi có cấu hình | Phải tắt tường minh |
| Client eval nói giao thức `POST /act` của server Ψ₀, nhận 24 khung × 36 chiều; FluxVLA phục vụ qua ZMQ | Cần một server `/act` bọc model FluxVLA; không sửa `eval_batch` |

## Cách làm

**[Đề xuất] Claude, 31/12/2026.**

1. **FluxVLA là chương trình ngoài**, như Ψ₀ hiện nay: bản clone ghim commit, môi trường Python riêng, adapter gọi bằng tiến trình con. Không chép mã FluxVLA vào repo. Adapter cài `TrainerAdapter` và `PolicyAdapter`, không import `torch` hay `fluxvla` khi nạp package.
2. **Ánh xạ action nằm một chỗ.** `action_map` đọc chiều hằng từ stats của tập train, ghi danh sách chiều bỏ và giá trị vào `action_map.json` cạnh checkpoint. Khi phục vụ, server đọc đúng file đó. Nếu một chiều không thật sự là hằng thì từ chối.
3. **Kiểm nạp trọng số.** Sau khi nạp, adapter so danh sách tham số bị bỏ qua với danh sách cho phép (rỗng với SmolVLA 32 chiều). Có tham số lạ thì dừng.
4. **Danh sách trọng số được dùng** `configs/models/fluxvla-weights.yaml`: tên, revision, license, được dùng thương mại hay không. Adapter từ chối trọng số không có trong danh sách. Ban đầu chỉ có SmolVLA và SmolVLM2.
5. **Đi từ rẻ tới đắt:** test CPU, train 200 bước tại máy, rồi mới đóng băng RunPlan cho run dài.
6. **Luật đọc viết trước khi train.** Cùng tập train, cùng 180 lượt của run M: tập điều kiện `conditions.sha256` `bbec07e31ee022ac46d59e5322628c226519abe76363160ccbdb78b68725d348`, cảnh `jig2`, bộ chấm bản 2, 3 lượt mỗi điều kiện. Đơn vị thống kê là điều kiện, hiệu ghép cặp, bootstrap 10 000 lần, như [tray-jig.md](../../he/tray-jig.md) mục 6. Mốc: run M 136/180, 75,6 %, khoảng tin cậy 70,0–81,1.

Hiệu so với run M chỉ được quy cho **cả hệ model và cách train**, không cho riêng kiến trúc: hai bên khác dữ liệu pretrain, kích thước, công thức train và cách nối chunk (server Ψ₀ chạy `--rtc`, bản đầu của story này không).

## Tiêu chí chấp nhận

1. Package `flywheel-fluxvla` có mặt trong workspace, import-linter và lệnh mypy của CI; làn và nhân bị cấm import nó. PR này kèm dòng change log ở 03, do Hiếu quyết.
2. Contract test của `TrainerAdapter` và `PolicyAdapter` qua trên CPU với tiến trình giả.
3. `action_map`: đi và về trên toàn bộ tập run M cho action giống từng bit ở 30 chiều còn lại và đúng hằng số ở 6 chiều kia. Test từ chối khi chiều khai hằng lại thay đổi, và khi số chiều còn lại vượt 32.
4. Cấu hình train sinh ra có `action_key='action'`, `window_start_idx=0`. Test đọc vài mẫu qua loader thật của FluxVLA và so với parquet: khung đầu của chunk là action của chính khung quan sát.
5. Nạp `smolvla_base` không bỏ qua tham số nào ngoài danh sách cho phép. Test với một tensor sai cỡ phải làm lệnh dừng với lỗi.
6. Không gửi gì ra ngoài: tiến trình train và phục vụ có `WANDB_MODE=disabled`, `HF_HUB_OFFLINE=1`, không có biến `FEISHU_*`. Bằng chứng: lần chạy thử 200 bước hoàn tất trong môi trường không có mạng.
7. Chạy thử tại máy: 200 bước train, loss giảm, lưu và nạp lại checkpoint, server trả 24 × 36 số hữu hạn. Ghi thực đo: bộ nhớ GPU, bước mỗi giây, độ trễ mỗi lần gọi.
8. Một điều kiện của cảnh `jig2` chạy hết qua `eval_batch` không sửa mã, có dòng outcome hợp lệ.
9. RunPlan của run dài đã đóng băng, ghim commit FluxVLA, revision trọng số, sha256 tập train, số bước, trần chi phí và sha256 của khối luật đọc, trước khi job GPU bắt đầu.
10. Run dài và 180 lượt eval xong; kết quả ghi ở `docs/he/fluxvla-smolvla.md` theo đúng luật đọc, kèm lỗi theo bước và dòng sổ chi phí thực đo. Kết quả âm vẫn giữ.

## Nhiệm vụ

- [x] 1. Viết story (file này)
- [ ] 2. PR khung, nhánh `chore-fluxvla-package`: package rỗng, `pyproject.toml` gốc, `uv.lock`, lệnh mypy trong CI, change log 03 (AC 1)
- [ ] 3. Adapter chạy trên CPU (AC 2–6)
  - [ ] 3.1 `action_map`
  - [ ] 3.2 Sinh cấu hình train và lệnh train, môi trường tắt mạng
  - [ ] 3.3 Danh sách trọng số và phép kiểm nạp
  - [ ] 3.4 Server `/act` và `PolicyAdapter`
- [ ] 4. Cài FluxVLA ở commit ghim, ghi lệnh cài và phiên bản thật vào tài liệu
- [ ] 5. Chạy thử 200 bước và một điều kiện eval (AC 4, 6–8)
- [ ] 6. Luật đọc, RunPlan, đóng băng (AC 9)
- [ ] 7. Run dài và eval; Hiếu chạy (AC 10)
- [ ] 8. Tài liệu, sổ chi phí, kiểm tra đủ

## Phạm vi file

Theo 07 mục 3.1. File story luôn được sửa. Nhiệm vụ 2 đi bằng PR riêng nên không khai file dùng chung ở đây.

- `packages/flywheel-fluxvla/`
- `configs/models/fluxvla-smolvla.yaml`
- `configs/models/fluxvla-weights.yaml`
- `configs/runplans/tray/`
- `docs/he/fluxvla-smolvla.md`
- `docs/g0/ledger/DA-57.csv`

## Ngoài phạm vi

- GR00T N1.7 và π0.5. GR00T N1.7 nhận tới 132 chiều nên không cần bỏ chiều; là ứng viên cho story kế.
- RTC cho SmolVLA, chạy trên robot thật, Jetson, tối ưu tốc độ suy luận.
- Đưa Ψ₀ vào FluxVLA.

## Chỗ cần PO quyết

1. Thêm package `flywheel-fluxvla` và sửa 03 (AC 1).
2. Số bước của run dài. Đề xuất cho SmolVLA thấy cùng số mẫu với run M (100 000 bước × batch 16 = 1,6 triệu mẫu); chốt sau khi có tốc độ thực đo.
3. Máy train và trần chi phí. Tập run M là `public` nên dùng Colab được; dữ liệu nội bộ thì không.
4. `tray-jig.md` mục 6 ghi hai lần eval cùng một checkpoint đã lệch nhau tới 5 trên 60 lượt, nên hiệu nhỏ sẽ là "chưa phân biệt được". Chấp nhận mức phân giải này, hay thêm lượt cho cả hai bên.

## Ghi chú cho người làm

- `NormalizeStatesAndActions` chia cho độ lệch chuẩn cộng 1e-6. Chiều state 31 của tập run M cũng là hằng số; kiểm giá trị sau chuẩn hóa ở nhiệm vụ 3.2.
- FluxVLA nhận `max_steps` hoặc `max_epochs`, không nhận cả hai.
- Cấu hình mẫu SmolVLA của FluxVLA dùng ba camera; tập run M có một camera 360 × 640 ở 50 khung/giây.
- File cấu hình phỏng theo mẫu của FluxVLA phải giữ dòng bản quyền và ghi là đã sửa.
- `flywheel_psi0.policy.wire` đã có bộ mã hóa của `/act`; dùng lại, không viết bản thứ hai.
- Ngày 31/12/2026 máy làm việc này không có bản cài SIMPLE và không nối được tới `rtx3060`. Dựng lại trước nhiệm vụ 5.
- Job GPU chỉ Hiếu chạy, từ RunPlan đã đóng băng.

## Kiểm thử

- `uv run pytest packages/flywheel-fluxvla`; test cần FluxVLA thật gắn marker `gpu`
- `uv run ruff check`, `uv run mypy` (lệnh đủ ở README gốc), `uv run pytest`, `uv run lint-imports`
- `python3 scripts/repo/check_links.py`
- `python3 scripts/repo/pr_guard.py --base origin/master --head HEAD --branch "$(git branch --show-current)"`

## Người phụ trách

- Làm: Dương Đình Hiếu, cùng Claude
- Duyệt và merge: Dương Đình Hiếu (người duy nhất, 07 mục 3.4)

## Change log

| Ngày | Nội dung | Người |
|---|---|---|
| 31/12/2026 | Tạo story | Hiếu (soạn với Claude) |
