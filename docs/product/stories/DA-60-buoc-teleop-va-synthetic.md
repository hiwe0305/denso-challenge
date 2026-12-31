# DA-60 · Chia bước cho teleop và synthetic, ngưỡng QA theo nguồn

## Trạng thái

| Trường | Giá trị |
|---|---|
| Trạng thái | Đã duyệt 31/12/2026, chờ DA-56 merge |
| Người làm | Hiếu, cùng Claude |
| Làn | Làn Dữ liệu |
| Nguồn yêu cầu | Hiếu, 31/12/2026: các tuyến còn lại cũng phải tốt hơn |
| Nhãn | [Lõi] · `area:data` |
| Sprint | Sau vòng chung kết; Hiếu chốt lịch |
| Ước lượng | Mã: khoảng 2 giờ phiên làm việc của Claude (ước lượng, so với DA-56). Chưa gồm giờ gán 20 episode của người và giờ duyệt |
| Phụ thuộc | DA-56 merge (cùng sửa `qa/checks.py`); `label-vocab.yaml` của DA-59 nhiệm vụ 1.1; bản parquet **và `gen_log.jsonl`** của bốn đợt synthetic khay từ 24/11/2026, chép về máy chạy (hiện không có ở máy này) |

## Story

Là người train policy, tôi muốn episode teleop và synthetic cũng chia thành bước có câu lệnh, dùng cùng từ vựng với egocentric, và cờ QA của synthetic phải mang thông tin, để lọc và trộn ba nguồn theo từng bước.

Thiết kế: [design 31/12/2026](../../superpowers/specs/2026-12-31-data-labeling-design.md), mục 7 và 8.

## Tiêu chí chấp nhận

1. Bộ cắt teleop đọc chiều tay và đế từ khóa `step_signals` của file embodiment; không có chỉ số chiều trong code. Năm bước mịn và bốn mốc theo bảng ở design mục 7. Ghi ra `steps.parquet`, không đổi định dạng release. Test trên hai layout khác nhau.
2. Trên synthetic khay có `phases` (1.301 episode; 595 episode của hai đợt 22/11/2026 không có): báo tỉ lệ mốc lệch ≤ 0,3 giây và tỉ lệ episode ra đúng số bước, chia tập chỉnh và tập chấm. Mục tiêu 90 % và 95 %.
3. Trên 20 episode psi-data hai bàn do người gán: báo cùng hai số đó, để riêng với synthetic.
4. Episode có số sự kiện không khớp chuỗi bước thì bị `flag` và không được điền bước.
5. Synthetic có `phases` thì bước lấy từ planner, `label_source = rule`. Ánh xạ pha sang động từ nằm trong cấu hình; pha lạ bị từ chối.
6. `configs/data/qa-synthetic.yaml`: phát lại động lực học ghi số đo, không gắn cờ, bằng giá trị `on_fail: record` mới trong bộ nạp. Teleop không đổi quyết định nào; so file trước và sau.
7. Báo tỉ lệ `flag` của 1.896 episode synthetic trước và sau, kèm phép kiểm nào gắn cờ.
8. Báo cáo release có phần đa dạng: phủ điều kiện, phân bố độ dài, khoảng cách tới episode gần nhất.
9. `docs/g0/data-steps.md` ghi các số trên.

## Nhiệm vụ

- [ ] 1. Bộ cắt bước từ action, test (AC 1, 4)
- [ ] 2. Bước của synthetic từ `phases` (AC 5)
- [ ] 3. Chấm bộ cắt trên synthetic, rồi trên 20 episode psi-data (AC 2, 3)
- [ ] 4. Ngưỡng QA theo nguồn (AC 6, 7)
- [ ] 5. Báo cáo đa dạng, tài liệu (AC 8, 9)

## Phạm vi file

Theo 07 mục 3.1. File story luôn được sửa.

- `packages/flywheel-data/src/flywheel/data/`, trừ `ingest/egocentric/`, `annotate/deid/`, `export/egodex.py`, `export/human1m/`
- `packages/flywheel-data/tests/`
- `configs/data/`, trừ `egocentric.yaml`
- `configs/embodiments/` (chỉ khóa `step_signals`)
- `docs/g0/data-steps.md`

## Ngoài phạm vi

- Dùng model cho teleop hay synthetic: design 27/10/2026 mục 6.7.3 đã chọn luật.
- Kiểm trùng, kiểm câu lệnh, kiểm độ trễ action–state (DA-56).
- Sinh thêm dữ liệu; đổi planner.

## Ghi chú cho người làm

- Làn không import adapter. `phases` nằm trong bản ghi lượt sinh của `flywheel-simple`; đọc file, không import package.
- Planner cắt bước tay ở 0,08 rad nên `action_jump.arm` của synthetic luôn đúng 0,08.

## Kiểm thử

- `uv run pytest packages/flywheel-data`
- `uv run ruff check`, `uv run mypy`, `uv run pytest`, `uv run lint-imports`
- `python3 scripts/repo/check_links.py` và `pr_guard.py`

## Change log

| Ngày | Nội dung | Người |
|---|---|---|
| 31/12/2026 | Tạo story | Hiếu (soạn với Claude) |
| 31/12/2026 | Duyệt cùng design | Hiếu |
