# DA-56 · Core 1: pipeline dữ liệu cho robot bất kỳ và lỗi của dữ liệu robot thật

## Trạng thái

| Trường | Giá trị |
|---|---|
| Trạng thái | Xong các nhiệm vụ 2/1/2027, chờ duyệt PR cuối |
| Người làm | Hiếu, làm cùng Claude (Hiếu chốt 31/12/2026) |
| Làn | Làn Dữ liệu (`flywheel.data`); một PR hợp đồng nhỏ ở nhân (`flywheel-contracts`) |
| Nguồn yêu cầu | Hiếu, 31/12/2026: phát triển chắc từng core trước. Core 1 là Data và QA/QC |
| Nhãn | [Lõi] · `area:data` · `area:core` |
| Sprint | Sau vòng chung kết; Hiếu chốt lịch |
| Ước lượng | Khoảng 3 giờ phiên làm việc của Claude cho nhiệm vụ 3–6 (ước lượng; nhiệm vụ 1 và 2 hết 0,5 giờ theo `Time-spent`), chưa gồm thời gian Hiếu duyệt PR. Thay ước lượng cũ 20 giờ, vốn so với các story do người làm (DA-03, DA-17, DA-27) |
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
| `configs/data/inject.yaml` | 11 loại lỗi, không loại nào là cảm biến đứng hình hay state trễ | QA chưa có phép kiểm riêng cho hai lỗi này |
| `qa.yaml`: `replay_kinematic` để `when_missing: skip` | Không có báo cáo phát lại động học thì phép kiểm tự bỏ qua, không báo | Chạy `fw data qa` thiếu lớp này vẫn ra kết quả "đạt" |
| `qa/checks.py` | Không có phép so nội dung giữa các episode; `task_instruction` chỉ kiểm câu lệnh có mặt | Episode trùng và câu lệnh sai không bị bắt |

`qa.yaml` và `replay.yaml` đã nhận đường dẫn từ dòng lệnh, nên robot mới chỉ cần file ngưỡng riêng.

Số đo làm cơ sở cho phạm vi (31/12/2026; 99 episode psi-data hai bàn, cấy lỗi trong bộ nhớ, coi số khung video bằng số dòng; đây là số thăm dò để chọn phạm vi, không phải số của AC 8):

| Lỗi | Chỉ các phép kiểm luôn chạy | Thêm phát lại động học |
|---|---|---|
| NaN, rơi khung, vượt giới hạn khớp, rò hạt giống holdout | 99/99 mỗi loại | 99/99 mỗi loại |
| Sai đơn vị độ–radian | 95/99 | 95/99 |
| Nhảy khớp | 91/99 | 91/99 |
| Đảo dấu một chiều action | 22/99 | 87/99 |
| Lệch timestamp | 0/99 | 99/99 |
| Nhãn thành công sai | 0/99 | 31/99 |
| Trùng episode; sai câu lệnh | 0/99 mỗi loại | 0/99 mỗi loại |
| **Gộp 11 loại lỗi đang có** | **604/1089 (55 %)** | **799/1089 (73 %)** |

Ba lỗi từng đề xuất, đo khi có phát lại động học: đồng hồ trôi 0,1 % bị bắt 97/99; state đứng 1 giây chỉ 6/99; state trễ 3 và 5 khung chỉ 2/99 và 17/99.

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
4. **Hai loại lỗi mới**, mỗi loại có một phép kiểm bằng code, không dùng model:

   | Loại | Cấy | Phép kiểm |
   |---|---|---|
   | `state_frozen` | Giữ nguyên state của một nhóm khớp trong một đoạn, action vẫn chạy | Độ dài đoạn state không đổi trong khi action của nhóm đó thay đổi |
   | `action_state_lag` | Dịch state trễ thêm vài khung so với action | Độ trễ cho tương quan action–state lớn nhất, so với độ trễ của dữ liệu sạch |

   Cả hai dùng mã `D2` có sẵn (lệch đồng bộ hoặc rơi khung), nên không thêm mã vào design. Trên psi-data sạch, độ trễ action–state ổn định (trung vị 5 khung ở task hai bàn, 4 khung ở HugContainer), nên so với độ trễ sạch là khả thi. Không làm `clock_drift`: phát lại động học đã bắt 97/99 ở mức trôi 0,1 %.
5. **Hai phép kiểm cho lỗi đã có trong bộ cấy nhưng QA chưa bắt**:

   | Loại lỗi | Phép kiểm | Mã, mức |
   |---|---|---|
   | `duplicate_episode` | Băm nội dung state và action của từng episode, không băm tên file hay chỉ số; hai episode cùng băm là trùng, giữ bản đầu | `D5`, `reject` bản sau |
   | `wrong_task_instruction` | Câu lệnh phải thuộc danh sách câu lệnh khai cho nguồn đó | `D6`, `quarantine` |

   Phép băm chỉ bắt bản sao y nguyên. Gần trùng nằm ngoài story này. Danh sách câu lệnh chỉ bắt câu ngoài danh sách; nguồn có nhiều task mà tráo hai câu hợp lệ cho nhau thì phép này không thấy, và báo cáo phải ghi rõ điều đó.
6. **Phát lại động học là bắt buộc trong `fw data qa`** cho nguồn robot. Lệnh tự chạy bước này khi chưa có báo cáo. Không chạy được (thiếu file ngưỡng của robot) thì episode bị `flag` với lý do, không bỏ qua im lặng. Phát lại động lực học giữ như cũ: tùy chọn, chỉ gắn cờ.
7. **Đo tách tập.** Ngưỡng chỉnh trên một bộ lỗi cấy, khóa lại, rồi chấm một lần trên bộ khác có seed cấy và episode khác.

## Tiêu chí chấp nhận

1. Hợp đồng: `ActionDimension.unit` và một giá trị `source_detail` cho teleop robot thật (đề xuất `robot_teleop`) đã merge bằng PR riêng. JSON cũ không có `unit` vẫn đọc được. Schema JSON sinh lại; test chỉ ra hash nào đổi và không RunPlan đã đóng băng nào bị vô hiệu.
2. `configs/embodiments/toy_wheeled_hand.yaml` validate được. Dataset mẫu LeRobot v2.1 của robot này, sinh ngay trong test, chạy đủ `fw data ingest`, `qa`, `release`, `report` với mã thoát 0.
3. Không còn số chiều hay chỉ số chiều của G1 trong `packages/flywheel-data/src/` ngoài phần đọc cấu hình. Test chạy cùng pipeline trên hai layout khác số chiều.
4. Action ghép với state theo tên. Test đổi thứ tự cột state: kết quả không đổi. Test đảo dấu một khớp: phép `joint_mapping` nêu đúng tên khớp đó.
5. Trục nâng tính bằng mét không bao giờ sinh lỗi `unit_deg_rad`; khớp tính bằng rad vẫn bị bắt khi ghi bằng độ, trên cả hai robot.
6. Việc tách cấu hình (nhiệm vụ 3) không đổi kết quả của G1: mọi test hiện có của `flywheel-data` qua mà không sửa kỳ vọng, và QA trên một dataset G1 có sẵn ở máy cho các quyết định theo episode giống hệt trước và sau (so file, ghi bằng chứng vào commit). Các phép kiểm của nhiệm vụ 4 được phép đổi kết quả; mỗi episode đổi quyết định phải nêu phép kiểm gây ra.
7. Hai lỗi mới và hai phép kiểm mới: `state_frozen`, `action_state_lag` có phép cấy và phép kiểm; `duplicate_episode`, `wrong_task_instruction` có phép kiểm. Mỗi loại có test cho thấy phép kiểm không báo trên bản sạch và báo trên bản có lỗi. `inject.yaml` và `qa.yaml` có khóa tương ứng.
8. Số đo trên tập chấm (không phải tập chỉnh ngưỡng), ít nhất 20 episode mỗi loại lỗi và ít nhất 100 episode sạch: precision gộp ≥ 0,90 và recall gộp ≥ 0,80 cho cả bộ 13 loại lỗi, đo trên `fw data qa` với phát lại động học bật. Báo thêm recall từng loại, khoảng Wilson 95 % và tỉ lệ báo nhầm trên bản sạch. Không đạt thì ghi số thật và để AC này mở; không nới ngưỡng sau khi xem tập chấm.
9. Dữ liệu nội bộ được chặn từ đầu: nguồn `robot_teleop` bắt buộc khai `data_class`, không có mặc định `public`.
10. `fw data qa` trên nguồn robot luôn có kết quả phát lại động học cho mọi episode, hoặc một `flag` nêu lý do vì sao không có. Có test cho cả hai nhánh.
11. `docs/g0/data-new-robot.md`: các bước thêm một robot, danh sách thông tin cần xin, và bảng số của AC 8.

## Nhiệm vụ

- [x] 1. Viết story (file này)
- [x] 2. PR hợp đồng, nhánh `DA-56-contract` (AC 1): #314, merge 2/1/2027
  - [x] 2.1 Mở issue "Contract change: …" nêu hai trường và lý do (#315)
  - [x] 2.2 `unit`, `source_detail`, schema JSON, file mẫu, test tương thích
- [x] 3. Pipeline theo cấu hình robot (AC 2–6)
  - [x] 3.1 `toy_wheeled_hand.yaml`, đơn vị cho `g1.yaml`, bộ sinh dataset mẫu trong test
  - [x] 3.2 Bộ đọc và ghi LeRobot theo layout và `columns`
  - [x] 3.3 Đăng ký nguồn và `embodiment_id` theo cấu hình (AC 9)
  - [x] 3.4 Kiểm động học theo tên và đơn vị
  - [x] 3.5 Cấy lỗi theo đơn vị của layout
  - [x] 3.6 So kết quả G1 trước và sau
- [x] 4. Phép kiểm mới (AC 7, 10)
  - [x] 4.1 `state_frozen`, `action_state_lag`: cấy, kiểm, test
  - [x] 4.2 Kiểm trùng episode bằng băm nội dung
  - [x] 4.3 Kiểm câu lệnh theo danh sách của nguồn
  - [x] 4.4 Phát lại động học bắt buộc trong `fw data qa`
- [x] 5. Chỉnh ngưỡng trên tập chỉnh, khóa, chấm một lần trên tập chấm (AC 8)
  - [x] 5.1 Luật chia tập chỉnh và tập chấm (`configs/data/qa-split.yaml`); mã lỗi của phát lại động học ở design mục 10
  - [x] 5.2 Phát lại động học: mã theo nguyên nhân, bù độ trễ, bỏ khớp gần như đứng yên
  - [x] 5.3 Hiệu chỉnh trên cả tập chỉnh rồi khóa ngưỡng; liệt kê episode hai bàn đổi quyết định
  - [x] 5.4 Chấm một lần trên tập chấm, ghi số thật
- [x] 6. Tài liệu và kiểm tra đủ (AC 11)
  - [x] 6.1 `fw data ingest` từ chối bằng một dòng khi không đọc được dataset
  - [x] 6.2 `docs/g0/data-new-robot.md`, làm thử đủ các bước với một robot ngoài repo

## Phạm vi file

Theo 07 mục 3.1. File story luôn được sửa.

- `packages/flywheel-contracts/` (chỉ PR hợp đồng của nhiệm vụ 2)
- `packages/flywheel-testkit/` (chỉ file mẫu của nhiệm vụ 2)
- `packages/flywheel-data/src/flywheel/data/`
- `packages/flywheel-data/tests/`
- `configs/embodiments/`
- `configs/data/`
- `docs/g0/data-new-robot.md`
- `docs/product/11-remaining-work.md` (checklist, cập nhật theo từng commit)
- `docs/superpowers/specs/2026-10-27-g1-psi0-demo-design.md` (chỉ mã lỗi của phát lại động học ở mục 10; Hiếu chốt 2/1/2027)

Trong `packages/flywheel-data/`, không sửa `ingest/egocentric/`, `annotate/deid/`, `export/egodex.py` và `export/human1m/`.

## Ngoài phạm vi

- Camera đứng hình, sai hiệu chuẩn camera, người lọt vào khung hình. Các lỗi này phải đọc hoặc ghi lại video, trong khi bộ cấy hiện không đụng video. Làm ở story sau.
- Lỗi `clock_drift` (đã có phát lại động học bắt); phát hiện gần trùng.
- Đổi model của Agent QA/QC, phân đoạn bước tự động, bộ đọc định dạng ngoài LeRobot (ví dụ rosbag, MCAP).
- Kết luận về chất lượng trên dữ liệu robot thật: story này chỉ đo trên lỗi cấy.

## Chỗ cần PO quyết

1. Người làm: **đã chốt 31/12/2026**, Hiếu làm cùng Claude. Không phải sửa 07.
2. Tên nguồn `robot_teleop` và năm giá trị của `unit`. PR hợp đồng làm theo đề xuất; chốt khi duyệt PR đó.
3. Phạm vi phép kiểm: **đã chốt 31/12/2026**: bỏ `clock_drift`, giữ `state_frozen` và `action_state_lag`, thêm kiểm trùng và kiểm câu lệnh, bắt buộc phát lại động học.
4. Mốc 0,90 và 0,80 là giả định trong kế hoạch, chưa có số đo nào đứng sau.
5. Tập sạch: **đã chốt 2/1/2027**. Mười task teleop G1 khác của psi-data `e78fb93`, 981 episode, chia đôi từng task; tập hai bàn và HugContainer chỉ dùng để chỉnh. Luật ở `configs/data/qa-split.yaml`.
6. Phát lại động học: **đã chốt 2/1/2027**. So action với state có bù độ trễ, bỏ qua khớp di chuyển dưới 2 % tầm của nó, không kiểm độ trễ của thân, và mang mã theo nguyên nhân (design mục 10).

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
| 31/12/2026 | Đổi phạm vi theo số đo trên psi-data: bỏ `clock_drift`, thêm kiểm trùng episode và kiểm câu lệnh, bắt buộc phát lại động học trong `fw data qa`; AC 6, 7, 8 sửa, AC 10 mới (AC 10 cũ thành 11) | Hiếu (soạn với Claude) |
| 2/1/2027 | AC 8 đạt: recall gộp 0,874, precision gộp 0,909, báo nhầm trên bản sạch 9,0 % ([số đo](../../g0/data-new-robot.md)) | Hiếu (soạn với Claude) |
| 2/1/2027 | Chốt tập sạch cho AC 8, ba điểm sửa phát lại động học và mã lỗi theo nguyên nhân; thêm design mục 10 và checklist vào phạm vi file; tách nhiệm vụ 5 | Hiếu (soạn với Claude) |
| 2/1/2027 | Xong nhiệm vụ 6. Làm thử thấy hai giới hạn mới, ghi ở checklist E9 và E10: action delta lọt QA, hiệu chỉnh không cảnh báo khi ghép sai khớp | Hiếu (soạn với Claude) |
