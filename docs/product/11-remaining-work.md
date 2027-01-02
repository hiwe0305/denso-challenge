# 11 · Checklist việc còn lại

_Cập nhật: 2/1/2027. Người giữ: Hiếu, cùng Claude._

Đánh `[x]` khi việc đạt dòng "Xong khi". Chi tiết và tiêu chí đầy đủ nằm trong file story; nếu lệch nhau thì story đúng.

## Tổng quan

| Core | Story | Tình trạng | Đang chờ |
|---|---|---|---|
| 1 · Dữ liệu và QA | [DA-56](stories/DA-56-pipeline-nhieu-robot-va-loi-du-lieu-that.md) | Xong cả 6 nhiệm vụ; AC 8 đạt | Hiếu duyệt PR cuối |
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
- [x] **B2. Chỉnh ngưỡng trên tập chỉnh rồi khóa.** Khóa 2/1/2027: `qa-2@0a7a3aa6e59b`, `replay-2@090c51d4e921`.
- [x] **B3. Chấm một lần trên tập chấm.** Đạt 2/1/2027: recall gộp 0,874 (mốc 0,80), precision gộp 0,909 (mốc 0,90), 28 lỗi mỗi loại, báo nhầm 41/458 episode sạch. Chi tiết và giới hạn ở [data-new-robot.md](../g0/data-new-robot.md).
- [x] **B4. Viết [data-new-robot.md](../g0/data-new-robot.md)**: cách thêm một robot, thông tin cần xin. Đã làm thử đủ các bước với một robot không có trong repo, 2/1/2027.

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
- [ ] **E2. Nhãn thành công sai không bị phát hiện**: 0/28 trên tập chấm. Cần phát lại động lực học hoặc người xem.
- [ ] **E3. Dữ liệu khay chưa chạy qua các phép kiểm mới** của DA-56.
- [x] **E4. 7 khớp tay trái của G1 chưa có ngưỡng ở phép kiểm `joint_mapping`.** Có từ lần hiệu chỉnh 2/1/2027, vì các task mới dùng cả tay trái.
- [ ] **E5. `configs/data/qa.yaml` của G1 chưa khai nguồn `robot_teleop`.** Cần trước khi nhận teleop G1 thật.
- [ ] **E6. Episode bị cắt ngắn dễ bị loại nhầm.** Trong lần thử trên tập chỉnh, cắt đôi episode làm 11/28 episode bị báo `joint_mapping`. Cần xem lại trước khi nhận dữ liệu gồm nhiều đoạn ngắn.
- [ ] **E7. Ngưỡng nhảy khớp của cánh tay nay khá rộng**: 0,413 rad mỗi khung, trước là 0,087. Spec mục 4.4 đặt ở p99,9 nên hai episode lạ trong 680 quyết định con số này. Siết lại thì phải đổi spec và chấm lại trên tập khác.
- [ ] **E8. Đảo dấu action còn sót 10/28**, gồm 3 lỗi ở chiều cao và lệnh đế, nơi không có khớp để so.

- [ ] **E9. Action dạng delta đi qua QA mà không bị báo** (3/3 `pass` khi thử), chỉ để lại một dòng ghi chú. Nên chặn trước khi nhận dữ liệu từ robot lạ.
- [ ] **E10. Lệnh hiệu chỉnh không cảnh báo khi khớp ghép sai.** Khai sai thứ tự hai khớp thì ngưỡng ra âm (−0,90 và −0,76), và phép kiểm hai khớp đó mất tác dụng. Hiện người phải tự đọc.

## F. Dọn kho mã

- [x] **F1. Merge các nhánh còn mở**: #319 (DA-56 nhiệm vụ 4) và #320 (story DA-57, DA-58).
- [x] **F2. Sửa `check_links`** báo nhầm hai liên kết trong prompt của Console.
- [x] **F3. Sửa test Console chập chờn** khi máy tải nặng.
- [x] **F4. Quyết nhánh `chore-console-chat-sandbox-wip`**: Hiếu chốt ngày 2/1/2027 là để nguyên, chưa làm tiếp và không xóa. Nhánh chưa merge được: import hỏng, 27 lỗi mypy, chưa có test.
- [x] **F5. Xóa nhánh và worktree đã merge** (2/1/2027): 5 worktree và 142 nhánh. Gói khôi phục nằm ở `fwdata/repo-cleanup-2027-01-02/` trên máy chạy, không có trong git.
- [x] **F6. Tách mã dùng chung ra khỏi `conftest.py`.** 17 file test của Console và làn Đánh giá nay lấy từ `helpers_*.py`; `unit/diagnosis` và `unit/scorer` chạy chung được. `tests/repo/test_no_conftest_import.py` chặn việc import từ `conftest` quay lại.

## Thứ tự đề xuất

1. Duyệt PR cuối của DA-56 (B4) để đóng story.
2. Song song: A2 và A3, vì gán đáp án tốn công người nhất.
3. A6 và A7, để hai phiên khác bắt đầu core 2 và core 3.
4. DA-60 sau khi DA-56 đóng.
