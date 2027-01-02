# DA-58 · Core 3: phát lại episode trong MuJoCo và đo độ lệch cho robot bất kỳ

## Trạng thái

| Trường | Giá trị |
|---|---|
| Trạng thái | Nháp 31/12/2026, chờ Hiếu duyệt |
| Người làm | Hiếu, cùng Claude (Hiếu chốt 31/12/2026) |
| Làn | Ngoài ba làn: adapter `flywheel-simple`, module mới `twin`; không sửa nhân hay làn |
| Nguồn yêu cầu | Hiếu, 31/12/2026: phát triển chắc từng core trước. Core 3 là Simulation (MuJoCo, Isaac Sim) |
| Nhãn | [Adapter] · `area:sim` |
| Sprint | Sau vòng chung kết; Hiếu chốt lịch |
| Ước lượng | Cần ước lượng lại trước khi bắt đầu: số cũ (18 giờ) so với các story do người làm, còn story này làm cùng Claude |
| Phụ thuộc | Không còn: `toy_wheeled_hand.yaml` của [DA-56](DA-56-pipeline-nhieu-robot-va-loi-du-lieu-that.md) đã có trên `master` từ 2/1/2027. Không chờ robot thật |

## Story

Là người dựng bản mô phỏng của một trạm thật, tôi muốn phát lại một episode đã ghi trên mô hình MuJoCo của robot bất kỳ và nhận số đo độ lệch theo từng nhóm khớp, đế, đầu tay và vật, để biết mô phỏng đã đủ khớp với thật chưa và lệch ở đâu.

Hiện trạng, đọc code ngày 31/12/2026 ở `05ace607`:

- Phát lại đã có cho G1 (`flywheel_simple.replay`, DA-17) nhưng đi qua SIMPLE và decoupled WBC. Robot không dùng WBC thì không chạy được.
- `replay/compare.py` gắn cứng 31 khớp, ba nhóm và hai bàn tay của G1. Nó chỉ so khớp (rad), không so đế, đầu tay hay vật.
- Môi trường của repo không cài `mujoco`, nên CI không chạy được phép mô phỏng nào.

## Cách làm

**[Đề xuất] Claude, 31/12/2026.**

1. **Module mới `flywheel_simple.twin` chỉ dùng `mujoco` và `numpy`**, không import SIMPLE. Robot được mô tả bằng một file MJCF và một file ánh xạ `configs/sim/twin/<robot>.yaml`: chiều action → actuator, chiều state → khớp, thân của đầu tay, thân của vật, bước thời gian.
2. **Hai chế độ phát lại.** Động học: đặt thẳng state đã ghi, kiểm mô hình và ánh xạ. Động lực học: gửi action đã ghi, để vật lý tự chạy, đo độ lệch.
3. **Số đo có đơn vị và tên**, ghi ra `sim_gap.json`: sai lệch khớp (rad hoặc m), đế (m, rad), đầu tay (m, rad), vật (m, rad) với trung vị, p95 và lớn nhất; cộng độ trễ thời gian (khung).
4. **Kiểm công cụ bằng độ lệch biết trước.** Chưa có dữ liệu thật, nên "bản thật" là một bản mô phỏng thứ hai bị đổi một tham số đã biết. Công cụ phải đo ra đúng độ lệch đó và đúng chỗ. Đây là phép thử của công cụ, **không phải** kết quả Real2Sim.
5. **Robot thử** là `toy_wheeled_hand` của DA-56 (đế, trục nâng, tay 6 khớp, bàn tay 6 khớp), MJCF tự viết, không lấy mô hình của bên khác nên không vướng license.

## Tiêu chí chấp nhận

1. Phát lại động học của episode sinh từ chính mô hình đó cho sai lệch khớp, đế, đầu tay và vật ≤ 1e-6. Phát lại động lực học trên cùng mô hình, chạy hai lần, cho hai file `sim_gap.json` giống hệt nhau.
2. Độ lệch cấy vào được đo đúng, mỗi dòng một test:

   | Đổi ở "bản thật" | Công cụ phải báo |
   |---|---|
   | Trạm và vật dời 2 cm theo x | Vật lệch 2,0 ± 0,2 cm ngay từ khung đầu; khớp không lệch lúc chưa chạm vật |
   | Gốc tay gắn lệch 2 cm | Đầu tay lệch 2,0 ± 0,2 cm; khớp không lệch |
   | Action trễ 3 khung | Độ trễ 3 ± 1 khung |
   | Độ cứng bộ điều khiển tay giảm 20 % | Nhóm cánh tay lệch nhiều nhất trong các nhóm khớp |
   | Không đổi gì | Không số đo nào vượt ngưỡng |

3. Mốc "lệch đầu tay trung vị ≤ 2 cm" là tham số dòng lệnh. Test: lệch 1 cm thì đạt, lệch 3 cm thì không đạt, và kết quả nêu tên số đo quyết định.
4. File ánh xạ sai thì dừng trước khi mô phỏng và nêu tên chiều: thiếu actuator, thừa chiều, sai đơn vị, khớp không có trong MJCF.
5. Đổi robot chỉ bằng cấu hình: test chạy cùng mã trên robot thử và trên một biến thể khác số khớp.
6. `replay/compare.py` nhận nhóm từ ngoài, mặc định là nhóm của G1. Mọi test phát lại hiện có qua mà không sửa kỳ vọng.
7. Lệnh `python -m flywheel_simple.twin replay` đọc dataset LeRobot v2.1, có `--help`, ghi `sim_gap.json` và một bảng tóm tắt đọc được.
8. Test của `twin` chạy trên CPU trong CI, tổng dưới 60 giây (đo và ghi lại).
9. `docs/g0/twin.md`: cách thêm robot; danh sách cần xin (URDF hoặc MJCF, khối lượng, giới hạn, thông số bộ điều khiển, CAD trạm, hiệu chuẩn camera, tần số điều khiển, vị trí vật đã đo); giới hạn của số đo.

## Nhiệm vụ

- [x] 1. Viết story (file này)
- [ ] 2. PR phụ thuộc, nhánh `chore-twin-mujoco`: nhóm phụ thuộc tùy chọn `twin` của `flywheel-simple` (`mujoco`, `pyarrow`, `pyyaml`), `pyproject.toml` gốc, `uv.lock` (AC 8)
- [ ] 3. Mô hình và phát lại (AC 1, 4, 5)
  - [ ] 3.1 MJCF robot thử, bàn, một vật
  - [ ] 3.2 File ánh xạ và phép kiểm ánh xạ
  - [ ] 3.3 Phát lại động học và động lực học
- [ ] 4. Số đo và ngưỡng (AC 2, 3)
  - [ ] 4.1 `sim_gap.json`
  - [ ] 4.2 Năm phép thử độ lệch biết trước
- [ ] 5. Đọc dataset LeRobot v2.1 theo file embodiment của DA-56, dòng lệnh (AC 7)
- [ ] 6. `compare.py` nhận nhóm từ ngoài (AC 6)
- [ ] 7. Tài liệu và kiểm tra đủ (AC 9)

## Phạm vi file

Theo 07 mục 3.1. File story luôn được sửa. Nhiệm vụ 2 đi bằng PR riêng nên không khai file dùng chung ở đây.

- `packages/flywheel-simple/src/flywheel_simple/twin/`
- `packages/flywheel-simple/tests/twin/`
- `packages/flywheel-simple/src/flywheel_simple/replay/compare.py`
- `packages/flywheel-simple/tests/replay/`
- `configs/sim/twin/`
- `docs/g0/twin.md`

## Ngoài phạm vi

- Isaac Sim, ảnh render, mô hình của robot thật và trạm thật.
- Tự hiệu chỉnh tham số mô phỏng theo dữ liệu thật. Story kế, sau khi có episode thật để đo.
- Sinh dữ liệu hàng loạt và planner cho robot mới.
- Mọi kết luận "Real2Sim ≤ 2 cm": cần dữ liệu thật.

## Chỗ cần PO quyết

1. Người làm: **đã chốt 31/12/2026**, Hiếu làm cùng Claude. Không phải sửa 07.
2. Đặt module trong `flywheel-simple` (đề xuất, không thêm package) hay lập package MuJoCo riêng. Hướng `flywheel-mujoco` đã bỏ ở 07 bản 0.5.
3. Thêm `mujoco` vào khóa phụ thuộc của CI.
4. Mốc 2 cm tính trên trung vị của đầu tay. Kế hoạch ghi "khâu cuối"; chưa chốt có tính cả vật hay không.

## Ghi chú cho người làm

- `ReplayOutcome.from_json` của làn Dữ liệu từ chối khóa lạ, nên số đo mới ghi vào `sim_gap.json`, không thêm khóa vào `replay_outcomes.jsonl`.
- State sau action `k` so với state đã ghi `k + 1`, như `compare.outcome` đang làm.
- Phát lại vòng hở có tiếp xúc rất nhạy: trên dữ liệu teleop của tác giả chỉ 26/99 episode đạt lại task dù khớp bám tốt ([replay.md](../../g0/replay.md)). Vì vậy đọc độ lệch của vật tách khỏi độ lệch của khớp, và không dùng "phát lại thành công" làm số đo chính.
- Adapter này không được import làn `flywheel.data`; phần đọc parquet viết gọn trong `twin`.

## Kiểm thử

- `uv run pytest packages/flywheel-simple`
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
