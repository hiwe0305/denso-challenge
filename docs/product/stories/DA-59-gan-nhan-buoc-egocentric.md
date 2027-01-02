# DA-59 · Gán câu lệnh tự động cho từng bước của video egocentric

## Trạng thái

| Trường | Giá trị |
|---|---|
| Trạng thái | Đang làm từ 31/12/2026: phần mã xong, chờ người gán và vòng thử GPU |
| Người làm | Hiếu, cùng Claude. Tập đáp án: Hiếu và một thành viên chưa có tên (L1) |
| Làn | Làn Dữ liệu, phần egocentric |
| Nguồn yêu cầu | Hiếu, 31/12/2026: thêm model gán câu lệnh cho từng giai đoạn, có metric đủ tốt để chạy tự động |
| Nhãn | [Lõi] · `area:data` |
| Sprint | Sau vòng chung kết; Hiếu chốt lịch |
| Ước lượng | Mã: khoảng 3 giờ phiên làm việc của Claude (ước lượng, so với DA-56). Chưa gồm giờ gán tập đáp án của người, giờ GPU và giờ duyệt; ba phần này đo ở nhiệm vụ 2 và 6 |
| Phụ thuộc | Duyệt [design 31/12/2026](../../superpowers/specs/2026-12-31-data-labeling-design.md). Không chờ DA-56 |

## Story

Là người chuẩn bị dữ liệu, tôi muốn mỗi đoạn của video egocentric tự có một câu lệnh đúng, và hệ thống chỉ hỏi người khi không chắc, để thêm nhiều video mà không phải đọc lại từng clip.

Story xong khi **có số đo trên tập đáp án do người gán**, kể cả khi số đo nói chưa mở tự động được.

## Tiêu chí chấp nhận

1. `configs/data/label-vocab.yaml` có động từ kèm định nghĩa và template, và các task của tập đáp án. Cùng một nhãn luôn ra cùng một câu. Từ lạ hay khóa thiếu bị từ chối khi nạp.
2. `step_labels.json` ghi cho mỗi đoạn: nhãn có cấu trúc, câu trả lời thô của từng lượt, ý kiến của model kiểm, luồng và điều kiện đã trượt. Bước ghi ở `steps.parquet` (design mục 5.1). `segments.parquet` và export stage 1 không đổi: test so băm trước và sau.
3. Bảng gán đáp án sinh ra không chứa gợi ý của model hay mốc cũ. 100 clip được hai người gán độc lập; báo kappa từng trường và độ lệch mốc theo giây.
4. Cắt đoạn báo số cạnh mốc tỉ lệ cố định. Ranh giới của model chỉ được dùng khi nó hơn mốc này trên phần chỉnh.
5. Bộ chấm in đủ metric của design mục 6.2, hai mốc so bắt buộc, và khoảng bootstrap theo clip. Có test bằng model giả với đáp án biết trước cho từng metric.
6. Năm loại nhãn sai cố ý, ít nhất 30 mẫu mỗi loại, chỉ tồn tại trong bộ chấm. Test: nhãn cấy không vào được `steps.parquet`. Tỉ lệ bắt báo riêng cho model kiểm và cho cả luật chia luồng.
7. Mức `auto` bị từ chối khi không có báo cáo cổng đạt, hoặc khi danh sách từ, prompt, model hay ngưỡng đã đổi từ lần chấm. Có test cho từng trường hợp.
8. Lùi tự động về `assisted` theo luật của design mục 5.5. Có test.
9. Không khung hình nào ra ngoài máy của đội; episode chưa che danh tính bị chặn trước khi hỏi model.
10. `docs/g0/egocentric-labels.md`: bảng số trên 80 clip chấm, lần chấm thứ mấy, và kết luận mức được mở cho task khay. Không đạt thì ghi số thật.

## Nhiệm vụ

- [ ] 1. Danh sách từ và bảng gán đáp án (AC 1, 3)
  - [x] 1.1 `label-vocab.yaml`, bộ nạp, ghép câu
  - [ ] 1.2 Chọn 100 clip, chia 20 và 80, sinh bảng trống (31/12: mã xong, chạy thử được 60 clip khay; 40 clip EgoDex phải chạy trên laptop có video gốc)
- [ ] 2. Hai người gán, chốt chỗ khác nhau, tính đồng thuận (AC 3)
- [x] 3. Cắt đoạn: tỉ lệ theo task, bằng chứng độc lập, đo lệch (AC 4)
- [x] 4. Gán nhãn, kiểm nhãn, chia luồng (AC 2, 9)
- [x] 5. Bộ chấm, nhãn sai cố ý, cổng và lùi tự động (AC 5–8)
- [ ] 6. Vòng thử model trên 20 clip chỉnh; Hiếu chạy GPU từ RunPlan
- [ ] 7. Khóa cấu hình, chấm một lần trên 80 clip, viết kết quả (AC 10)

## Phạm vi file

Theo 07 mục 3.1. File story luôn được sửa.

- `packages/flywheel-data/src/flywheel/data/ingest/egocentric/`
- `packages/flywheel-data/src/flywheel/data/qa/egocentric.py`
- `packages/flywheel-data/src/flywheel/data/egocentric_cli.py`
- `packages/flywheel-data/tests/unit/egocentric/`
- `configs/data/egocentric-steps.yaml`, `configs/data/label-vocab.yaml`
- `configs/runplans/` (chỉ RunPlan của vòng thử và lần chấm)
- `docs/g0/egocentric-labels.md`

## Ngoài phạm vi

- Fine-tune model gán nhãn; sửa pose E-A; che danh tính; export stage 1 và Human-1M.
- Mở `auto` cho task của EgoDex.
- Dùng từng bước làm mẫu train (câu L4 của design).
- Đổi schema `Segment`. Nếu làn khác cần nhãn có cấu trúc thì mở PR hợp đồng riêng.

## Ghi chú cho người làm

- `RoboBrain` cùng họ Qwen3-VL. Dùng nó làm model kiểm cho Qwen3-VL thì hai bên dễ sai giống nhau.
- Model trả lời lệch theo vị trí lựa chọn (6/13 lần chọn khung đầu, 6/11/2026). Luôn xáo thứ tự.
- Trên clip khay, luật theo thứ tự bước đã đúng gần hết. Đừng báo độ đúng mà thiếu mốc này.
- `egocentric.yaml` có `threshold_version` theo mã băm file; đổi file là đổi phiên bản ngưỡng. Vì vậy cấu hình của bước nằm ở `egocentric-steps.yaml`.
- Chỗ code khác design 31/12/2026, Hiếu đã đồng ý giữ cả bốn (2/1/2027):
  - Luật tay theo quãng đường cổ tay của pose E-B (5.1) chưa làm; model tự trả lời trường `hand`. Cần trước khi mở mức nào cho EgoDex, không cần cho clip khay.
  - Mức `assisted` cũng đòi báo cáo cổng đạt cột `assisted` của 6.2.
  - Clip của task không có trong danh sách từ thì không chạy, chỉ báo số lượng. Design ghi là chuyển `review`.
  - Người duyệt phải đánh dấu `seen` cho từng clip đã xem. Bảng chưa đánh dấu thì không được ghi.
- Phần người đã duyệt nằm ở `step_review.json`; lần chạy sau của model không ghi đè.
- Kế hoạch: [2026-12-31-DA-59](../../superpowers/plans/2026-12-31-DA-59-egocentric-step-labels.md).

## Kiểm thử

- `uv run pytest packages/flywheel-data`
- `uv run ruff check`, `uv run mypy`, `uv run pytest`, `uv run lint-imports`
- `python3 scripts/repo/check_links.py` và `pr_guard.py`

## Change log

| Ngày | Nội dung | Người |
|---|---|---|
| 31/12/2026 | Tạo story | Hiếu (soạn với Claude) |
| 31/12/2026 | Duyệt cùng design | Hiếu |
| 2/1/2027 | Giữ bốn chỗ code khác design (mục Ghi chú cho người làm) | Hiếu |
