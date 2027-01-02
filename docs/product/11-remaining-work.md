# 11 · Checklist việc còn lại

_Cập nhật: 2/1/2027. Người giữ: Hiếu, cùng Claude._

Đánh `[x]` khi việc đạt dòng "Xong khi". Chi tiết và tiêu chí đầy đủ nằm trong file story; nếu lệch nhau thì story đúng.

## Tổng quan

| Core | Story | Tình trạng | Đang chờ |
|---|---|---|---|
| 1 · Dữ liệu và QA | [DA-56](stories/DA-56-pipeline-nhieu-robot-va-loi-du-lieu-that.md) | Xong nhiệm vụ 1–4 trên 6; đang làm nhiệm vụ 5 | Claude chạy thử bộ chấm trên tập chỉnh, rồi khóa ngưỡng |
| 1 · Dữ liệu và QA | [DA-59](stories/DA-59-gan-nhan-buoc-egocentric.md) | Mã xong, chưa có số đo | Người gán đáp án, GPU |
| 1 · Dữ liệu và QA | [DA-60](stories/DA-60-buoc-teleop-va-synthetic.md) | Chưa bắt đầu | DA-56 xong |
| 2 · FluxVLA | [DA-57](stories/DA-57-adapter-fluxvla-smolvla.md) | Story nháp | Hiếu duyệt story |
| 3 · Mô phỏng | [DA-58](stories/DA-58-phat-lai-do-do-lech-sim.md) | Story nháp | Hiếu duyệt story |

## A. Việc chỉ Hiếu làm được

- [x] **A1. Chốt tập sạch để chấm QA (DA-56).** Chốt 2/1/2027: mười task teleop G1 khác của psi-data, chia đôi từng task.
- [ ] **A2. Chọn người gán thứ hai (DA-59).** Mở khóa A3.
- [ ] **A3. Hai người gán độc lập 60 clip khay.** Bảng trống và hướng dẫn ở `fwdata/labels/gold/two_table/` trên máy trạm (`HOWTO.md`, `sheet-a.csv`, `sheet-b.csv`). Xong khi hai bảng đã điền đủ.
- [ ] **A4. Sinh bảng 40 clip EgoDex trên laptop**, nơi có video gốc, rồi hai người gán như A3.
- [ ] **A5. Chạy GPU vòng thử gán nhãn** trên 20 clip chỉnh, từ RunPlan do Claude soạn. Cần A3 và A4 trước.
- [ ] **A6. Duyệt story DA-57** và trả lời mục "Chỗ cần PO quyết": thêm package, số bước train, máy và trần chi phí, mức phân giải của phép so.
- [ ] **A7. Duyệt story DA-58** và trả lời mục "Chỗ cần PO quyết": chỗ đặt module, thêm `mujoco` vào CI, cách tính mốc 2 cm.

## B. Core 1 · Dữ liệu và QA

### DA-56 · Pipeline cho robot bất kỳ

- [x] **B1. Chia tập chỉnh và tập chấm**, khác episode và khác seed cấy. Chỉnh: 680 episode (487 của mười task mới, 99 hai bàn, 94 HugContainer). Chấm: 494 episode, chưa mở, sẽ bỏ các bản trùng. Luật ở [qa-split.yaml](../../configs/data/qa-split.yaml).
- [x] **B2a. Sửa phát lại động học** theo ba điểm Hiếu chốt 2/1/2027: bù độ trễ, bỏ khớp gần như đứng yên, mã lỗi theo nguyên nhân. Hai bàn: chỉ episode 80 và 84 đổi, `flag` sang `pass`. HugContainer: 92 `reject` trước đây, nay cả 94 `pass`.
- [ ] **B2. Chỉnh ngưỡng trên tập chỉnh rồi khóa.** Xong khi file ngưỡng đã commit, trước khi mở tập chấm.
- [ ] **B3. Chấm một lần trên tập chấm.** Mục tiêu: precision gộp ≥ 0,90 và recall gộp ≥ 0,80 trên 13 loại lỗi, ít nhất 20 episode mỗi loại. Không đạt thì ghi số thật và để AC 8 mở.
- [ ] **B4. Viết `docs/g0/data-new-robot.md`**: cách thêm một robot, thông tin cần xin, bảng số của B3.

### DA-59 · Gán câu lệnh cho từng bước egocentric

- [ ] **B5. Tính độ đồng thuận hai người gán** và chốt chỗ khác nhau. Cần A3, A4.
- [ ] **B6. Soạn RunPlan vòng thử** cho A5.
- [ ] **B7. Khóa cấu hình, chấm một lần trên 80 clip**, viết `docs/g0/egocentric-labels.md`. Xong khi có kết luận task khay được mở mức nào (`shadow`, `assisted` hay `auto`).

### DA-60 · Chia bước teleop và synthetic

- [ ] **B8. Bộ cắt bước từ action** cho teleop, không gắn cứng chiều của G1.
- [ ] **B9. Lấy bước của synthetic từ `phases`** của planner.
- [ ] **B10. Chấm bộ cắt.** Mục tiêu: 90 % mốc lệch ≤ 0,3 giây, 95 % episode ra đúng số bước. Phần teleop cần người gán 20 episode psi-data.
- [ ] **B11. Ngưỡng QA riêng cho synthetic**, báo tỉ lệ gắn cờ trước và sau.
- [ ] **B12. Báo cáo đa dạng của release** và `docs/g0/data-steps.md`.

## C. Core 2 · FluxVLA (DA-57)

Bắt đầu sau A6, làm ở phiên riêng.

- [ ] **C1. PR khung package** `flywheel-fluxvla`.
- [ ] **C2. Adapter chạy trên CPU**: ánh xạ action, lệnh train không gửi gì ra ngoài, kiểm nạp trọng số, server `/act`.
- [ ] **C3. Dựng máy GPU**: FluxVLA ở commit ghim và môi trường SIMPLE.
- [ ] **C4. Chạy thử** 200 bước train và một điều kiện eval.
- [ ] **C5. Viết luật đọc và đóng băng RunPlan** trước khi train dài.
- [ ] **C6. Hiếu chạy run dài và 180 lượt eval**; ghi kết quả vào `docs/he/fluxvla-smolvla.md`, kể cả khi kém Ψ₀.

## D. Core 3 · Mô phỏng (DA-58)

Bắt đầu sau A7, làm ở phiên riêng. Không chờ dữ liệu robot thật.

- [ ] **D1. PR thêm phụ thuộc `mujoco`.**
- [ ] **D2. Mô hình robot thử và phát lại** động học, động lực học.
- [ ] **D3. Số đo độ lệch** `sim_gap.json` và năm phép thử với độ lệch biết trước.
- [ ] **D4. Đọc dataset LeRobot v2.1 và dòng lệnh.**
- [ ] **D5. Cho `compare.py` nhận nhóm khớp từ ngoài.**
- [ ] **D6. Viết `docs/g0/twin.md`.**

## E. Giới hạn đã biết của QA

Chưa có story. Hiếu quyết việc nào đáng làm.

- [ ] **E1. Một cảm biến khớp chết lẻ không bị phát hiện**, vì phép kiểm đứng hình xét cả nhóm khớp.
- [ ] **E2. Nhãn thành công sai hay bị sót**: hai lỗi sót trong lần thử 39 lỗi đều thuộc loại này.
- [ ] **E3. Dữ liệu khay chưa chạy qua các phép kiểm mới** của DA-56.
- [x] **E4. 7 khớp tay trái của G1 chưa có ngưỡng ở phép kiểm `joint_mapping`.** Có từ lần hiệu chỉnh 2/1/2027, vì các task mới dùng cả tay trái.
- [ ] **E5. `configs/data/qa.yaml` của G1 chưa khai nguồn `robot_teleop`.** Cần trước khi nhận teleop G1 thật.

## F. Dọn kho mã

- [x] **F1. Merge các nhánh còn mở**: #319 (DA-56 nhiệm vụ 4) và #320 (story DA-57, DA-58).
- [x] **F2. Sửa `check_links`** báo nhầm hai liên kết trong prompt của Console.
- [x] **F3. Sửa test Console chập chờn** khi máy tải nặng.
- [ ] **F4. Quyết nhánh `chore-console-chat-sandbox-wip`**: làm tiếp hay bỏ. Nhánh chưa merge được: import hỏng, 27 lỗi mypy, chưa có test.
- [ ] **F5. Xóa nhánh và worktree đã merge**, sau khi Hiếu đồng ý danh sách.
- [ ] **F6. Tách mã dùng chung ra khỏi `conftest.py`.** 17 file test của Console và làn Đánh giá import thẳng từ `conftest`, nên chạy chung hai thư mục có thể lỗi import (ví dụ `unit/diagnosis` với `unit/scorer`). Chạy cả bộ trên CI vẫn qua.

## Thứ tự đề xuất

1. A1, rồi B1 đến B4 để đóng DA-56.
2. Song song: A2 và A3, vì gán đáp án tốn công người nhất.
3. A6 và A7, để hai phiên khác bắt đầu core 2 và core 3.
4. DA-60 sau khi DA-56 đóng.
