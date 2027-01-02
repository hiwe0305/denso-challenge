# Dữ liệu của robot mới và độ tin cậy của QA (DA-56)

Cách thêm một robot và danh sách thông tin cần xin: viết ở nhiệm vụ 6 của [DA-56](../product/stories/DA-56-pipeline-nhieu-robot-va-loi-du-lieu-that.md).

## Số đo của AC 8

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
