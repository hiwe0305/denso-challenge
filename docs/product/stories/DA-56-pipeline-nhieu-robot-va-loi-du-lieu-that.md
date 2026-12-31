# DA-56 · Core 1: pipeline dữ liệu cho robot bất kỳ và lỗi của dữ liệu robot thật

## Trạng thái

| Trường | Giá trị |
|---|---|
| Trạng thái | Đang làm từ 31/12/2026 |
| Người làm | Hiếu, làm cùng Claude (Hiếu chốt 31/12/2026) |
| Làn | Làn Dữ liệu (`flywheel.data`); một PR hợp đồng nhỏ ở nhân (`flywheel-contracts`) |
| Nguồn yêu cầu | Hiếu, 31/12/2026: phát triển chắc từng core trước. Core 1 là Data và QA/QC |
| Nhãn | [Lõi] · `area:data` · `area:core` |
| Sprint | Sau vòng chung kết; Hiếu chốt lịch |
| Ước lượng | 20 giờ (ước lượng). Mốc so, giờ thực đo từ `Time-spent`: DA-03 17,7 giờ, DA-27 27,3 giờ, DA-17 10,3 giờ |
| Phụ thuộc | Không chờ dữ liệu ngoài. Nhiệm vụ 3 trở đi chờ PR hợp đồng (nhiệm vụ 2) merge |

## Story

Là người nhận dữ liệu từ một robot mới, tôi muốn mô tả robot đó bằng một file cấu hình rồi chạy đủ `fw data ingest`, `qa`, `release`, `report` mà không sửa code, và muốn QA bắt được các lỗi hay gặp khi ghi dữ liệu trên robot thật, để ngày có dataset thật chỉ còn việc điền cấu hình và hiệu chỉnh ngưỡng.

Hiện trạng, đọc code ngày 31/12/2026 ở `05ace607`:

| Chỗ | Đang gắn cứng với G1 | Hệ quả với robot khác |
|---|---|---|
| `ingest/lerobot.py` | `STATE_DIM = 32`, `ACTION_DIM = 36`; tên cột `states`, `action` | Không đọc được dataset có số chiều khác hoặc dùng cột `observation.state` |
| `inject/data_defects.py` | Khớp là `range(31)`, góc là khớp cộng chiều 35 | Cấy lỗi sai chiều |
| `replay_check/kinematic.py` | Coi mọi chiều có giới hạn là góc tính bằng rad; ghép action với state theo cùng chỉ số | Trục nâng tính bằng mét bị kiểm như góc; ghép nhầm chiều khi hai bên xếp khác thứ tự |
| `ingest/sources.py` và `EpisodeMetadata.source_detail` | Danh sách nguồn cố định, không có nguồn teleop robot thật; `embodiment_id` của ba nguồn đều là `g1_sonic_dwbc@1` | Không đăng ký được nguồn mới |
| `configs/data/inject.yaml` | 11 loại lỗi, không loại nào là cảm biến đứng hình, state trễ hay đồng hồ trôi | QA chưa có phép kiểm riêng cho ba lỗi này |

`qa.yaml` và `replay.yaml` đã nhận đường dẫn từ dòng lệnh, nên robot mới chỉ cần file ngưỡng riêng.

## Cách làm

**[Đề xuất] Claude, 31/12/2026.**

1. **Robot thử là một robot nhỏ tự đặt ra**, `toy_wheeled_hand`: đế bánh xe, trục nâng, một tay, một bàn tay nhiều ngón. Không dùng số liệu của robot thật nào. Nó được chọn để phá các giả định của G1:

   | Nhóm | Action (16 chiều) | State (16 chiều) |
   |---|---|---|
   | Đế | vx, vy (m/s), vyaw (rad/s) | x, y (m), yaw (rad) |
   | Trục nâng | 1 chiều (m), có giới hạn | 1 chiều (m) |
   | Cánh tay | 6 khớp (rad) | 6 khớp (rad) |
   | Bàn tay | 6 khớp (rad) | 6 khớp (rad) |

   File state cố ý xếp bàn tay trước cánh tay, để phép ghép theo chỉ số phải sai.
2. **Đơn vị là một trường của hợp đồng.** `ActionDimension.unit` (`rad`, `m`, `rad/s`, `m/s`, `none`; mặc định trống). Không suy "là góc" từ "có giới hạn".
3. **Layout của state và tên cột nằm trong file embodiment**: khóa `state_layout` (dùng lại kiểu `ActionLayout`) và `columns`. File không có hai khóa này chạy như hiện nay.
4. **Ba loại lỗi mới**, mỗi loại có một phép kiểm bằng code, không dùng model:

   | Loại | Cấy | Phép kiểm |
   |---|---|---|
   | `state_frozen` | Giữ nguyên state của một nhóm khớp trong một đoạn, action vẫn chạy | Độ dài đoạn state không đổi trong khi action của nhóm đó thay đổi |
   | `action_state_lag` | Dịch state trễ thêm vài khung so với action | Độ trễ cho tương quan action–state lớn nhất, so với độ trễ của dữ liệu sạch |
   | `clock_drift` | Thời gian state trôi dần so với `frame_index / fps` | Độ dốc của sai lệch thời gian trên cả episode |

   Cả ba đề xuất dùng mã `D2` có sẵn (lệch đồng bộ hoặc rơi khung), nên không thêm mã vào design.
5. **Đo tách tập.** Ngưỡng chỉnh trên một bộ lỗi cấy, khóa lại, rồi chấm một lần trên bộ khác có seed cấy và episode khác.

## Tiêu chí chấp nhận

1. Hợp đồng: `ActionDimension.unit` và một giá trị `source_detail` cho teleop robot thật (đề xuất `robot_teleop`) đã merge bằng PR riêng. JSON cũ không có `unit` vẫn đọc được. Schema JSON sinh lại; test chỉ ra hash nào đổi và không RunPlan đã đóng băng nào bị vô hiệu.
2. `configs/embodiments/toy_wheeled_hand.yaml` validate được. Dataset mẫu LeRobot v2.1 của robot này, sinh ngay trong test, chạy đủ `fw data ingest`, `qa`, `release`, `report` với mã thoát 0.
3. Không còn số chiều hay chỉ số chiều của G1 trong `packages/flywheel-data/src/` ngoài phần đọc cấu hình. Test chạy cùng pipeline trên hai layout khác số chiều.
4. Action ghép với state theo tên. Test đổi thứ tự cột state: kết quả không đổi. Test đảo dấu một khớp: phép `joint_mapping` nêu đúng tên khớp đó.
5. Trục nâng tính bằng mét không bao giờ sinh lỗi `unit_deg_rad`; khớp tính bằng rad vẫn bị bắt khi ghi bằng độ, trên cả hai robot.
6. G1 không đổi: mọi test hiện có của `flywheel-data` qua mà không sửa kỳ vọng. QA trên một dataset G1 có sẵn ở máy cho các quyết định theo episode giống hệt trước và sau thay đổi (so file, ghi bằng chứng vào commit).
7. Ba lỗi mới: mỗi loại có phép cấy, phép kiểm, và test cho thấy phép kiểm không báo trên bản sạch và báo trên bản có lỗi. `inject.yaml` và `qa.yaml` có khóa tương ứng.
8. Số đo trên tập chấm (không phải tập chỉnh ngưỡng), ít nhất 20 episode mỗi loại lỗi và ít nhất 100 episode sạch: precision gộp ≥ 0,90 và recall gộp ≥ 0,80 cho cả bộ lỗi. Báo thêm recall từng loại, khoảng Wilson 95 % và tỉ lệ báo nhầm trên bản sạch. Không đạt thì ghi số thật và để AC này mở; không nới ngưỡng sau khi xem tập chấm.
9. Dữ liệu nội bộ được chặn từ đầu: nguồn `robot_teleop` bắt buộc khai `data_class`, không có mặc định `public`.
10. `docs/g0/data-new-robot.md`: các bước thêm một robot, danh sách thông tin cần xin, và bảng số của AC 8.

## Nhiệm vụ

- [x] 1. Viết story (file này)
- [ ] 2. PR hợp đồng, nhánh `DA-56-contract` (AC 1)
  - [ ] 2.1 Mở issue "Contract change: …" nêu hai trường và lý do
  - [ ] 2.2 `unit`, `source_detail`, schema JSON, file mẫu, test tương thích
- [ ] 3. Pipeline theo cấu hình robot (AC 2–6)
  - [ ] 3.1 `toy_wheeled_hand.yaml`, đơn vị cho `g1.yaml`, bộ sinh dataset mẫu trong test
  - [ ] 3.2 Bộ đọc và ghi LeRobot theo layout và `columns`
  - [ ] 3.3 Đăng ký nguồn và `embodiment_id` theo cấu hình (AC 9)
  - [ ] 3.4 Kiểm động học theo tên và đơn vị
  - [ ] 3.5 Cấy lỗi theo đơn vị của layout
  - [ ] 3.6 So kết quả G1 trước và sau
- [ ] 4. Ba lỗi mới: cấy, kiểm, test (AC 7)
- [ ] 5. Chỉnh ngưỡng trên tập chỉnh, khóa, chấm một lần trên tập chấm (AC 8)
- [ ] 6. Tài liệu và kiểm tra đủ (AC 10)

## Phạm vi file

Theo 07 mục 3.1. File story luôn được sửa.

- `packages/flywheel-contracts/` (chỉ PR hợp đồng của nhiệm vụ 2)
- `packages/flywheel-testkit/` (chỉ file mẫu của nhiệm vụ 2)
- `packages/flywheel-data/src/flywheel/data/`
- `packages/flywheel-data/tests/`
- `configs/embodiments/`
- `configs/data/`
- `docs/g0/data-new-robot.md`

Trong `packages/flywheel-data/`, không sửa `ingest/egocentric/`, `annotate/deid/`, `export/egodex.py` và `export/human1m/`.

## Ngoài phạm vi

- Camera đứng hình, sai hiệu chuẩn camera, người lọt vào khung hình. Các lỗi này phải đọc hoặc ghi lại video, trong khi bộ cấy hiện không đụng video. Làm ở story sau.
- Đổi model của Agent QA/QC, phân đoạn bước tự động, bộ đọc định dạng ngoài LeRobot (ví dụ rosbag, MCAP).
- Kết luận về chất lượng trên dữ liệu robot thật: story này chỉ đo trên lỗi cấy.

## Chỗ cần PO quyết

1. Người làm: **đã chốt 31/12/2026**, Hiếu làm cùng Claude. Không phải sửa 07.
2. Tên nguồn `robot_teleop` và năm giá trị của `unit`. PR hợp đồng làm theo đề xuất; chốt khi duyệt PR đó.
3. Ba lỗi mới dùng mã `D2`, hay cần mã riêng (khi đó phải sửa design mục 10).
4. Mốc 0,90 và 0,80 là giả định trong kế hoạch, chưa có số đo nào đứng sau.

## Ghi chú cho người làm

- `kinematic.joint_dims` chọn chiều bằng `limit_low is not None`. Đây là chỗ trục nâng bị nhầm thành góc.
- `load_qa_config` đòi đúng tập nhóm action của layout, nên robot mới cần file `qa-<robot>.yaml` riêng; không thêm nhóm vào `qa.yaml` của G1.
- `configs/data/replay.yaml` do lệnh `calibrate` ghi, không sửa tay.
- `unit` làm `model_dump` của `ActionLayout` có thêm khóa. Kiểm mọi chỗ băm layout trước khi merge PR hợp đồng.
- Bản sao có lỗi cấy không bao giờ vào release train; đáp án `DefectManifest` chỉ bộ chấm đọc.

## Kiểm thử

- `uv run pytest packages/flywheel-contracts packages/flywheel-data`
- `uv run ruff check`, `uv run mypy` (lệnh đủ ở README gốc), `uv run pytest`, `uv run lint-imports`
- `python3 scripts/repo/check_links.py`
- `python3 scripts/repo/pr_guard.py --base origin/master --head HEAD --branch "$(git branch --show-current)"`

## Người phụ trách

- Làm: Hiếu, cùng Claude
- Duyệt và merge: Dương Đình Hiếu (người duy nhất, 07 mục 3.4)

## Change log

| Ngày | Nội dung | Người |
|---|---|---|
| 31/12/2026 | Tạo story | Hiếu (soạn với Claude) |
| 31/12/2026 | Chốt người làm: Hiếu cùng Claude. Bắt đầu nhiệm vụ 2 | Hiếu |
