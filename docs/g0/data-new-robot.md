# Dữ liệu của robot mới và độ tin cậy của QA (DA-56)

Thêm một robot là viết ba file cấu hình, không sửa mã. Tài liệu này gồm thông tin cần xin từ bên có robot, các bước làm, cách đọc kết quả hiệu chỉnh, và số đo của QA. Story: [DA-56](../product/stories/DA-56-pipeline-nhieu-robot-va-loi-du-lieu-that.md).

**Hai điều phải biết trước:**

- Chỉ nhận robot có **action là vị trí khớp tuyệt đối**. Action dạng delta hoặc tọa độ đầu tay có thể đi qua QA mà không bị báo ([mục 4](#4-những-gì-qa-không-thấy)).
- Ngưỡng lấy từ dữ liệu sạch của chính robot đó. Dữ liệu dùng để hiệu chỉnh mà có lỗi thì ngưỡng hỏng theo, và không lệnh nào báo.

## 1. Thông tin cần xin

Phần này gửi được nguyên văn cho bên có robot.

### Bắt buộc

| Cần gì | Vì sao | Điền vào đâu |
|---|---|---|
| Tên từng chiều của action và của state, **theo đúng thứ tự cột** | Hai bên ghép với nhau theo tên. Sai thứ tự thì mọi phép so khớp đều sai | `action_layout`, `state_layout` |
| Nghĩa của action: vị trí khớp tuyệt đối, delta, vận tốc hay tọa độ đầu tay | Chỉ vị trí tuyệt đối mới so được với state | Quyết định có nhận hay không |
| Đơn vị từng chiều | Chỉ nhận `rad`, `m`, `rad/s`, `m/s`, `none`. Độ hay mm phải đổi trước khi ingest | `unit` |
| Giới hạn dưới và trên của từng khớp, kèm nguồn (URDF, MJCF, datasheet) | Phép kiểm vượt giới hạn, và cách nhận ra đâu là khớp | `limit_low`, `limit_high` |
| Giá trị state là số đo từ cảm biến hay chép lại lệnh | State chép từ lệnh thì luôn khớp, nên các phép so khớp vô nghĩa | Ghi chú ở đầu file robot |
| Tần số ghi, và mốc thời gian lấy từ đồng hồ nào | QA đòi `timestamp` bằng `frame_index / fps`, lệch tối đa nửa khung | `fps` trong `meta/info.json` |
| Câu lệnh đúng nguyên văn của từng task | Câu ngoài danh sách bị cách ly | `task_instructions` |
| Mức bảo mật và giấy phép của dữ liệu | Lệnh ingest không có mặc định. `internal` và `restricted` không được gửi ra API bên ngoài | `--data-class`, `--license` |
| Trong video có người không | Nguồn robot **không** đi qua bước che danh tính, bước đó chỉ chặn nguồn egocentric | Hỏi Product Owner trước khi ingest |
| Ít nhất 40 episode sạch để hiệu chỉnh, và một phần khác để thử | Mỗi khớp cần chuyển động trong 10 episode mới có ngưỡng; bộ cấy lỗi mặc định cần từ 40 episode | Bước 3 và 5 |

### Nên có

- Bộ điều khiển đang dùng và độ trễ dự kiến. Dùng để đối chiếu với độ trễ đo được ở bước 3.
- Danh sách episode hỏng hoặc thất bại. QA chưa tự thấy nhãn thành công sai.
- Episode có cảnh kẹp vật: ngón tay dừng trên vật là bình thường, và ngưỡng phải học điều đó.
- Khớp nào thường không dùng đến.

### Định dạng file

LeRobot **v2.1**. Các điểm hay vướng:

| Gặp gì | Chuyện xảy ra |
|---|---|
| LeRobot v3 | `fw data ingest` từ chối. Phải xuất lại sang v2.1 |
| State, action kiểu float64 không đổi chính xác được sang float32 | Từ chối, kèm số giá trị bị đổi. Ghi float32 ngay từ nguồn; hệ thống không tự làm tròn |
| Mp4 phân mảnh (fragmented) | Từ chối, vì không đếm được số khung |
| State và action có tên chiều trong `info.json`, nhưng khác thứ tự file robot | Từ chối, nêu tên chiều bị lệch |
| Dataset nằm ngoài `$FW_ROOT` | Từ chối |

## 2. Các bước

Chạy từ gốc repo. Ví dụ dùng robot tên `lab_arm`, dataset ở `$FW_ROOT/lab_clean`.

### Bước 1. Viết `configs/embodiments/lab_arm.yaml`

Chép từ [toy_wheeled_hand.yaml](../../configs/embodiments/toy_wheeled_hand.yaml), file đó có đủ mọi khóa.

- `embodiment_id`: dạng `lab_arm@1`. Đổi bộ điều khiển hoặc thứ tự chiều thì tăng số.
- Khớp phải có **cùng tên** ở action và state. Thứ tự hai bên được khác nhau.
- Chỉ ghi giới hạn cho khớp. Chiều có giới hạn được coi là khớp; lệnh vận tốc thì để trống.
- `group`: các khớp cùng loại chuyển động, ví dụ `arm`, `hand`. Ngưỡng nhảy và độ trễ tính theo nhóm.
- Chiều đệm đặt `masked: true`. Chiều không có đơn vị đặt `unit: none`.
- `columns`: tên cột trong parquet, thường là `observation.state` và `action`.

### Bước 2. Ingest

```bash
uv run fw data ingest $FW_ROOT/lab_clean --source-detail robot_teleop \
  --license internal --data-class internal --layout configs/embodiments/lab_arm.yaml
```

Lệnh in ra thư mục `work`, các bước sau dùng nó.

### Bước 3. Hiệu chỉnh ngưỡng

Chép [qa-toy_wheeled_hand.yaml](../../configs/data/qa-toy_wheeled_hand.yaml) thành `configs/data/qa-lab_arm.yaml`, rồi sửa:

- `action_jump.thresholds`: đúng các nhóm của action, tạm để `0`.
- `action_state.lag` và `lag_tolerance`: đúng các nhóm có khớp, tạm để `null`.
- `task_instructions.robot_teleop`: các câu lệnh thật.

Chạy hai lệnh hiệu chỉnh:

```bash
uv run fw data qa <work> --calibrate \
  --config configs/data/qa-lab_arm.yaml --layout configs/embodiments/lab_arm.yaml
uv run python -m flywheel.data.replay_check calibrate $FW_ROOT/lab_clean \
  --calibration "lab_arm, 60 episode sạch, <ngày>" \
  --layout configs/embodiments/lab_arm.yaml --out configs/data/replay-lab_arm.yaml
```

Lệnh đầu chỉ in số, phải chép tay vào `qa-lab_arm.yaml` và sửa dòng `calibration`. Lệnh sau tự ghi file, không sửa tay file đó. **Đọc [mục 3](#3-đọc-kết-quả-hiệu-chỉnh) trước khi dùng số.**

### Bước 4. QA, release, báo cáo

```bash
uv run fw data qa <work> --config configs/data/qa-lab_arm.yaml \
  --layout configs/embodiments/lab_arm.yaml --replay-config configs/data/replay-lab_arm.yaml
uv run fw data report <work>
uv run fw data release <work> --name lab_v1
```

Quên `--replay-config` thì mọi episode bị `flag`, kèm lý do là ngưỡng của robot khác. Trang báo cáo có phần ghi chú: đọc các dòng `not checked` và `not judged`, đó là khớp hoặc nhóm mà QA **không kiểm**.

### Bước 5. Thử trên dữ liệu khác

- Chạy bước 2 và 4 trên các episode không dùng để hiệu chỉnh. Tỉ lệ bị báo ở đây là tỉ lệ báo nhầm.
- Cấy lỗi, rồi ingest và QA từng bản sao như một nguồn bình thường:

```bash
uv run python -m flywheel.data.inject.build --source $FW_ROOT/lab_clean \
  --out $FW_ROOT/lab_bench --layout configs/embodiments/lab_arm.yaml
```

Đáp án nằm trong `answers/`, chỉ bộ chấm đọc. `release` từ chối các bản sao này.

## 3. Đọc kết quả hiệu chỉnh

Lệnh hiệu chỉnh tin rằng dữ liệu sạch, nên người phải kiểm các dấu hiệu sau.

| Thấy gì | Nghĩa là |
|---|---|
| `mapping_correlation` của một khớp **âm hoặc gần 0** | Sai thứ tự cột, đảo dấu, hoặc action không phải vị trí tuyệt đối. Sửa file robot rồi chạy lại. Khớp tốt ra `0.5`, là mức trần |
| `mapping_correlation` thiếu một khớp | Khớp đó chuyển động trong chưa tới 10 episode, nên sẽ không được kiểm |
| `unit_ratio` lớn hơn 1 nhiều | Action và state khác đơn vị, hoặc state không theo kịp. Robot thử ra khoảng 1,02 |
| `limit_tolerance` lớn hơn `1.0e-05` | Dữ liệu "sạch" vượt giới hạn khớp: sai giới hạn hoặc sai đơn vị |
| `lag` bằng `null` | Nhóm gần như đứng yên, hoặc state không theo action |
| `lag_tolerance` lớn | Độ trễ không ổn định; phép kiểm độ trễ sẽ bắt kém |
| `state_frozen` lớn hơn 0 | Có đoạn cảm biến đứng yên trong dữ liệu sạch. Xem lại episode đó; nếu chấp nhận được thì đặt ngưỡng cao hơn một chút |

Ngưỡng nhảy khớp đặt ở p99,9, nên episode có bước nhảy lớn nhất trong tập hiệu chỉnh vẫn có thể bị `flag`. Đó là bình thường.

## 4. Những gì QA không thấy

- **Action delta.** Thử trên 3 episode, với giới hạn khớp có chứa số 0: cả 3 đều `pass`. Dấu vết duy nhất là dòng ghi chú `action_state_lag: not judged for arm`.
- **Nhãn thành công sai.** 0/28 trên tập chấm.
- **Một cảm biến chết lẻ** trong khi các khớp cùng nhóm vẫn chạy.
- **Lỗi hình ảnh.** Chỉ số khung video được kiểm; camera đứng hình, lệch hiệu chuẩn hay có người trong khung thì không.
- **Hai câu lệnh hợp lệ bị tráo cho nhau.**

## 5. Đã thử các bước này đến đâu

Ngày 2/1/2027, làm đủ năm bước với một robot tự đặt ra, không có trong repo: tay 7 khớp, kẹp tính bằng mét, state xếp khác action và có thêm một chiều lực. Dữ liệu sinh bằng script, mỗi episode 180 khung.

| Phép thử | Kết quả |
|---|---|
| Sửa mã để chạy được | Không |
| 60 episode dùng để hiệu chỉnh | 59 `pass`, 1 `flag` (bước nhảy lớn nhất) |
| 40 episode khác | 40 `pass` |
| 3 episode ghi bằng độ | 3 `reject`, có `unit_deg_rad` |
| 39 lỗi cấy, 13 loại | Bắt 36; sót 3 lỗi nhãn thành công |

Đây là phép thử **các bước làm**, không phải số đo chất lượng: dữ liệu quá sạch so với robot thật. Số đo chất lượng ở mục 6. Chưa có robot thật nào đi qua quy trình này. Các bước sau `release` (export để train) cũng chưa thử với robot khác G1.

## 6. Số đo của AC 8

**Đạt mốc.** Chấm một lần ngày 2/1/2027, trên lỗi cấy vào dữ liệu teleop G1 công bố của tác giả Ψ₀ (psi-data `e78fb93`).

| Số đo | Kết quả | Khoảng Wilson 95 % | Mốc |
|---|---|---|---|
| Recall gộp | 318/364 = 0,874 | 0,836–0,904 | ≥ 0,80 |
| Precision gộp | 318/350 = 0,909 | 0,874–0,934 | ≥ 0,90 |
| Báo nhầm trên bản sạch | 41/458 = 9,0 % | 6,7–11,9 % | chỉ báo cáo |

Precision chỉ vừa qua mốc: đầu dưới của khoảng nằm dưới 0,90.

### Cách đo

- Luật chia ở [qa-split.yaml](../../configs/data/qa-split.yaml), viết trước khi mở dữ liệu. Mười task chia đôi; 494 episode để chấm, bỏ 36 bản trùng, còn 458.
- Ngưỡng hiệu chỉnh trên 680 episode khác và commit trước khi mở tập chấm: `qa-2@0a7a3aa6e59b`, `replay-2@090c51d4e921`.
- Mỗi loại 28 lỗi: tám task cấy 3 mỗi loại, hai task ít episode cấy 2.
- Chạy bằng `fw data ingest` và `fw data qa` có phát lại động học. Chấm bằng `score_layer` của [bộ chấm DA-31](defect-bench.md): bắt được nghĩa là đúng episode **và đúng mã**. Agent QA/QC không tham gia.
- Kết quả và ba script nằm ở `fwdata/da56-score/` trên máy trạm, không commit.

### Theo loại lỗi

"Bị che" là lỗi rơi vào episode mà bản sạch đã bị báo cùng mã; lỗi đó tính là sót.

| Loại | Mã | Bắt được | Khoảng Wilson 95 % | Bị che |
|---|---|---|---|---|
| `nan_values` | D1 | 28/28 | 0,879–1 | 0 |
| `timestamp_sync_offset` | D2 | 28/28 | 0,879–1 | 0 |
| `drop_frames` | D2 | 27/28 | 0,823–0,994 | 1 |
| `state_frozen` | D2 | 27/28 | 0,823–0,994 | 1 |
| `action_state_lag` | D2 | 26/28 | 0,774–0,980 | 1 |
| `joint_limit_exceeded` | D3 | 28/28 | 0,879–1 | 0 |
| `unit_deg_rad` | D3 | 28/28 | 0,879–1 | 0 |
| `joint_jump` | D3 | 24/28 | 0,685–0,943 | 1 |
| `duplicate_episode` | D5 | 28/28 | 0,879–1 | 0 |
| `holdout_seed_leak` | D5 | 28/28 | 0,879–1 | 0 |
| `wrong_task_instruction` | D6 | 28/28 | 0,879–1 | 0 |
| `corrupted_success_label` | D6 | **0/28** | 0–0,121 | 0 |
| `action_sign_flip` | D7 | **18/28** | 0,458–0,793 | 1 |

| Mã | Precision |
|---|---|
| D1 | 28/28 |
| D2 | 108/113 |
| D3 | 80/99 |
| D5 | 56/56 |
| D6 | 28/28 |
| D7 | 18/26 |

### Giới hạn khi đọc số này

- **Precision trên dữ liệu thật sẽ thấp hơn.** Ở đây gần 80 % episode có lỗi cấy. Trên dữ liệu chủ yếu sạch, con số cần nhìn là tỉ lệ báo nhầm 9,0 %: trong 458 episode sạch có 22 `reject`, 17 `quarantine`, 2 `flag`.
- **Báo nhầm dồn vào ba task:** CloseDoor 12/50, BendPick 9/40, PushOfficeChair 8/50. Nguyên nhân chính là độ trễ của tay (17 episode) và `joint_mapping` (14). Đây là cận trên, vì dữ liệu gốc có thể có lỗi thật.
- **Không phép kiểm nào thấy nhãn thành công sai.** Cần phát lại động lực học hoặc người xem.
- **Đảo dấu còn sót 10/28:** 3 lỗi nằm ở chiều 31–35 (chiều cao, lệnh đế), không có khớp để so; các lỗi còn lại ở bàn tay và cánh tay, nơi khớp ít chuyển động hoặc ngưỡng thấp.
- Chỉ đo trên G1 trong mô phỏng, một bộ điều khiển, lỗi do đội tự cấy. Chưa nói gì về robot thật.
- Dữ liệu gốc có 52 trên 981 episode trùng từng bit state và action với một episode khác cùng task, nhiều nhất ở OpenTrashCan (28). Ai train trên các task này nên bỏ bản trùng.
