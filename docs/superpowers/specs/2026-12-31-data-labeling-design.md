# Design: gán câu lệnh tự động cho từng bước, và cập nhật tuyến teleop, synthetic

| Ngày | Phiên bản | Nội dung | Người viết |
|---|---|---|---|
| 31/12/2026 | 0.3 | Đổi tên file khi viết [kế hoạch DA-59](../plans/2026-12-31-DA-59-egocentric-step-labels.md): `step_labels.json`, `egocentric-steps.yaml`. Không đổi nội dung quyết định | Hiếu (soạn với Claude) |
| 31/12/2026 | 0.2 | Hiếu duyệt design và các đề xuất L2, L3, L4 thành **[Đã chốt]**. L1 còn thiếu tên người gán thứ hai | Hiếu (soạn với Claude) |
| 31/12/2026 | 0.1 | Bản đầu, hướng B (mục 4) | Hiếu (soạn với Claude) |

_Trạng thái: **đã duyệt 31/12/2026**, chưa có code. Tài liệu này sửa [design 27/10/2026](2026-10-27-g1-psi0-demo-design.md) ở ba chỗ: mục 6.3 (phát lại động lực học với synthetic), mục 6.6 (cắt đoạn và câu lệnh egocentric), mục 6.7.2 (model gán câu lệnh). Hai story thực hiện: [DA-59](../../product/stories/DA-59-gan-nhan-buoc-egocentric.md) và [DA-60](../../product/stories/DA-60-buoc-teleop-va-synthetic.md)._

## 0. Đọc nhanh

- Mục tiêu: mỗi đoạn thời gian của video egocentric có một câu lệnh đúng, và biết khi nào được bỏ người duyệt.
- Cách làm: tách việc **cắt đoạn** khỏi việc **gán nhãn**. Model không viết câu tự do; nó chọn động từ, vật, tay, nơi đi, nơi đến trong danh sách đóng. Code ghép thành câu.
- Model thứ hai kiểm lại từng nhãn. Đoạn nào hai bên không khớp thì người duyệt.
- Bước nằm ở file mới `steps.parquet`, cạnh `segments.parquet`. Dữ liệu train stage 1 hiện nay **không đổi**.
- Có **cổng tự động hóa**: ba mức `shadow`, `assisted`, `auto`. Chỉ lên mức khi số đo trên tập đáp án do người gán đạt ngưỡng.
- Teleop: cắt bước bằng code từ tín hiệu tay và đế. Synthetic: lấy bước thẳng từ pha của planner, và dùng chính các pha đó làm đáp án để chấm bộ cắt của teleop.

## 1. Mục đích

Egocentric là nguồn rẻ để có nhiều dữ liệu. Chỗ tắc là nhãn: hiện mỗi clip cần người đọc lại, và câu do model viết chưa từng được chấm. Cần một quy trình chạy tự động được, kèm bằng chứng rằng nhãn đủ đúng.

**Cần đạt**

1. Mỗi đoạn có nhãn có cấu trúc và một câu lệnh sinh từ nhãn đó.
2. Có số đo cho từng khâu (ranh giới, nhãn, bộ kiểm), trên đáp án do người gán.
3. Có luật rõ ràng để tự nhận, chuyển người, và tự lùi về chế độ có người.
4. Dữ liệu teleop và synthetic cũng chia bước, dùng cùng từ vựng và cùng dạng file.

**Không làm**

- Không fine-tune model gán nhãn ở đợt này.
- Không nhận dạng task mới ngoài danh sách từ; gặp thì chuyển người.
- Không đổi schema hợp đồng `Segment`. Nhãn có cấu trúc nằm trong file của làn Dữ liệu.
- Không sửa pose E-A, che danh tính, export stage 1. Quyết định 9/11/2026 giữ nguyên: mỗi clip khay là một mẫu train mang câu của cả task. Dùng bước làm mẫu train là việc sau (L4).

**Coi là thất bại, dù code chạy được**

- Mở chế độ tự động khi đáp án do model (kể cả Claude) làm ra.
- Báo "đúng 100 %" trên task có thứ tự bước cố định mà không nói rằng một luật đơn giản cũng đạt.
- Người đọc báo cáo không phân biệt được nhãn do luật, model hay người.

## 2. Dữ liệu hiện nay cho thấy gì

Đo ngày 31/12/2026 trên dữ liệu có ở máy. Đây là số thăm dò.

### 2.1 Clip khay đội tự quay (153 clip, trung vị 77 khung, 30 fps)

Mốc tham chiếu `lift`, `place`, `release` do Claude đọc từ 16 khung mỗi clip, độ phân giải khoảng 0,1–0,25 giây, 6 clip được người kiểm. Vì vậy dưới đây là so với **nhãn bạc**, chưa phải đáp án của người.

| Cách cắt | Lệch trung vị (khung): lift / place / release | tIoU trung bình 3 bước |
|---|---|---|
| Luật hiện tại (dừng tay, độ mở ngón) | 26 / không ra / không ra | không tính được |
| **Tỉ lệ cố định** (trung vị của các clip khác) | 2,5 / 2,1 / 1,3 | **0,854** |
| Dóng theo chuyển động và màu (DTW, 15 clip mẫu) | 2,0 / 3,0 / 2,0 | 0,820 |

- Luật hiện tại không tìm được mốc thả tay ở clip nào (0/153).
- Tỉ lệ cố định tốt vì các clip được cắt đầu đuôi giống nhau. Nó sẽ hỏng khi cách quay đổi. Nó là **mốc phải vượt**, không phải lời giải chung.
- Thứ tự bước luôn là với → bê → đặt. Khi đã có đoạn, luật "đoạn thứ nhất là với" cho nhãn đúng ở mọi clip này. Bộ này không đủ để chứng minh model gán nhãn tốt.

### 2.2 Model nhỏ gán nhãn khi đã cho đúng đoạn

`qwen2.5vl:3b` (Q4, chạy CPU), 12 clip khay, 36 đoạn, 4 khung mỗi đoạn, 4 lựa chọn đã xáo thứ tự:

- Đúng **17/36 (47 %)**, khoảng Wilson 95 %: 32–63 %.
- 26/36 câu trả lời là "đặt xuống". Bước bê chỉ đúng 2/12.

Kết luận: một model nhỏ hỏi một lượt không dùng được, kể cả khi ranh giới đúng. Phép thử này chưa nói gì về model lớn hơn.

### 2.3 EgoDex (218 episode)

- 111 task. Nhiều task không phải gắp và đặt: gấp giấy, xoay rubik, kéo khóa, buộc dây.
- Code hiện áp bố cục `pick_place` cho mọi task, và chỉ biết hai sự kiện nắm, thả. Nhãn sai bản chất ở các task đó.
- 333/411 sự kiện để mở; lý do chính là hai tay cùng hoạt động (283).
- RoboBrain chọn khung đầu tiên trong 6/13 câu hỏi ranh giới (lần chạy 6/11/2026): thiên lệch vị trí.
- Giấy phép CC-BY-NC-ND 4.0, câu Q-EGO-LIC còn mở.

### 2.4 Teleop và synthetic

| Nguồn | Thấy gì |
|---|---|
| psi-data hai bàn (99), HugContainer (94) | Mỗi episode một câu lệnh, không có bước. Đóng mở tay trong action rõ: hai bàn thường 2 sự kiện (khoảng 14 % và 98 % độ dài), HugContainer thường 6. Cờ đi bộ vụn (1–7 đoạn mỗi episode) |
| Synthetic khay S1 (6 đợt, 1.896 episode) | `replay_dynamic` gắn cờ **100 %** episode, `replay_success` trượt khoảng 39–54 % mỗi đợt. Cờ không phân biệt được tốt xấu |
| Synthetic khay S1 | Bốn đợt sinh từ 24/11/2026 (1.301 episode) có `phases` trong `gen_log.jsonl`: thời điểm vào từng pha của planner. Hai đợt 22/11/2026 (595 episode) sinh trước DA-46 nên không có. Đến nay `phases` mới dùng để cắt riêng bước đặt (`tray/cut.py`). File `gen_log.jsonl` không có ở máy này |

## 3. Ràng buộc

- Khung hình chỉ gửi tới máy của đội (`check_endpoint` trong `ingest/egocentric/vlm.py`). Không dùng API hosted.
- Video phải qua bước che danh tính trước, trừ ngoại lệ EgoDex đã chốt.
- Job GPU do Hiếu chạy, từ RunPlan. Code và CI chạy trên CPU với model giả.
- Model phải chạy được trên RTX 3060 12 GB, lần lượt từng model.
- EgoDex chỉ dùng để **chấm nội bộ** trong đợt này: không phát hành nhãn, không đưa nhãn vào export, cho tới khi Q-EGO-LIC chốt.
- Nhãn có lỗi cấy chỉ nằm trong bộ chấm, không bao giờ vào release.

## 4. Các cách đã xét

| Cách | Được | Mất | Kết quả |
|---|---|---|---|
| A. Giữ model viết câu tự do, người xem 20 % mẫu | Gần như không phải code | Không chấm được từng phần, không có luật để bỏ người | Loại |
| **B. Nhãn có cấu trúc, model thứ hai kiểm, có cổng** | Chấm được từng trường; biết đoạn nào cần người | Cần danh sách từ và tập đáp án do người gán | **Hiếu chọn 31/12/2026** |
| C. Một model video vừa cắt vừa viết câu | Ít code | Ranh giới khó tin. [StreamVLA](https://arxiv.org/pdf/2602.01100) dùng cách này và vẫn cần người sửa ranh giới | Chạy làm đối thủ của B trên cùng tập chấm |

Tham khảo: [ESPADA](https://arxiv.org/html/2512.07371v3) gán nhãn một episode rồi chuyển sang episode khác bằng DTW; [bộ metric cho phân đoạn bước robot](https://arxiv.org/abs/2403.17238); [EgoHOIBench](https://arxiv.org/abs/2405.17719) cho thấy model video góc nhìn người nhận động từ kém hơn danh từ.

## 5. Thiết kế tuyến egocentric (DA-59)

```
video đã che mặt + pose
   │
   ├─ 1. Cắt đoạn      tỉ lệ theo task  +  bằng chứng độc lập  → ranh giới, độ lệch giữa hai nguồn
   ├─ 2. Gán nhãn      model A chọn trong danh sách đóng, hỏi 3 lượt xáo thứ tự
   ├─ 3. Kiểm nhãn     model B xem ảnh và nhãn, trả lời đúng / sai / không rõ
   ├─ 4. Luật chia     auto │ review │ reject   (mỗi quyết định kèm lý do)
   └─ 5. Ghép câu      template → `steps.parquet`
```

### 5.1 Nhãn có cấu trúc

| Trường | Giá trị | Ghi chú |
|---|---|---|
| `verb` | Danh sách đóng, đợt đầu khoảng 20 động từ, có `other` | `other` luôn chuyển người |
| `object` | Danh sách vật khai cho task, có `other` | EgoDex lấy từ `objects` của bundle |
| `hand` | `left`, `right`, `both`, `unclear` | Với pose E-B, luật quãng đường cổ tay cho đáp án; model chỉ đối chiếu |
| `source`, `target` | Danh sách nơi khai cho task, hoặc `not_applicable`, `not_visible` | |

- Danh sách nằm ở `configs/data/label-vocab.yaml`: động từ (mỗi từ một định nghĩa một câu và một template), rồi từng task với vật, nơi, và chuỗi bước nếu cố định.
- Task không có trong file thì mọi đoạn đi `review`.
- Câu lệnh luôn sinh từ template, tiếng Anh, thể mệnh lệnh. Cùng một nhãn luôn ra cùng một câu.
- Nhãn đầy đủ, câu trả lời thô của từng lượt và quyết định chia luồng ghi vào `step_labels.json` của episode (file riêng, vì `annotate` ghi đè `labels.json`).

**Hai file, hai vai:**

| File | Chứa gì | Ai đọc |
|---|---|---|
| `segments.parquet` | Mẫu train, như hiện nay. Story này không ghi vào | QA, export stage 1 |
| `steps.parquet` (mới) | Các bước phủ kín episode; cùng cột với `segments.parquet`, thêm `route` | Bộ chấm, báo cáo; export chỉ đọc khi có quyết định riêng (L4) |

`route` là `auto`, `reviewed` hoặc `pending`. Bước chờ người vẫn có dòng với `pending`; người đọc file phải bỏ qua dòng này. `label_source` là `model` khi tự nhận, `human` khi người đã duyệt, `rule` khi chỉ luật quyết.

**Bước của task khay và task hai bàn:**

| Bước | Bắt đầu | Kết thúc |
|---|---|---|
| `reach` | Đầu episode | Vật rời mặt bàn thứ nhất (`lift`) |
| `carry` | `lift` | Vật bắt đầu hạ xuống bàn thứ hai (`place`) |
| `place` | `place` | **Cuối episode**; gồm cả thả tay và rút tay về |

Mốc `release` vẫn được người gán ghi lại để dùng sau, nhưng không tính vào tIoU. Cách chia này trùng với subtask đang xuất cho Human-1M.

### 5.2 Cắt đoạn

1. **Tỉ lệ theo task**: trung vị vị trí mốc trên phần chỉnh của tập đáp án. Chỉ dùng cho task có chuỗi bước cố định.
2. **Bằng chứng độc lập**, chọn một trong ba ứng viên bằng số đo trên phần chỉnh: luật dừng tay hiện có; dóng DTW theo chuyển động ảnh; model trả lời khung (cách C).
3. Hai nguồn lệch nhau quá 0,5 giây (giả định, chỉnh ở phần chỉnh) thì đoạn đó đi `review`.
4. Bằng chứng độc lập chỉ được **dời** ranh giới khi nó hơn tỉ lệ cố định trên phần chỉnh. Không hơn thì nó chỉ dùng để báo lệch. Trên clip khay, rất có thể tỉ lệ cố định sẽ được giữ.
5. Task không có chuỗi bước cố định: dùng luật dừng tay hoặc cách C, và luôn `review` cho tới khi có số đo riêng.

### 5.3 Gán nhãn và kiểm nhãn

- Mỗi đoạn lấy 8 khung đều nhau, kèm 2 khung ngay trước và 2 khung ngay sau, có ghi thời gian. Số khung là giả định, chỉnh ở phần chỉnh.
- Hỏi từng trường một câu, trả lời bằng chữ cái. Ba lượt, mỗi lượt xáo thứ tự lựa chọn. Ba lượt không giống nhau thì trường đó là "không chắc".
- Model kiểm không thấy tên bước hay thứ tự bước. Nó chỉ nhận khung hình và câu lệnh, rồi trả lời `correct`, `wrong`, `cannot_tell`.
- Trong mỗi đợt chạy, trộn thêm nhãn sai cố ý. Model kiểm nói "đúng" với chúng thì báo cáo phải hiện ra.

| Vai | Ứng viên | Giấy phép | Ghi chú |
|---|---|---|---|
| Gán nhãn | Qwen3-VL-8B; Qwen3.5-4B; RoboBrain 2.5-4B (đang dùng) | Hai model đầu Apache 2.0; RoboBrain kiểm model card | Chưa đo VRAM của bản 8B trên 3060 |
| Kiểm nhãn | Molmo2-4B | Apache 2.0 | Tháp ảnh SigLIP 2 khác Qwen3-VL, nhưng phần ngôn ngữ cũng là Qwen3. Độc lập **một phần**, nên phải đo tỉ lệ hai model cùng sai |

Chọn bằng số đo trên phần chỉnh, không theo benchmark công bố (nguyên tắc 6.7 của design 27/10). Ghi một `Decision` như vòng thử hiện có.

### 5.4 Luật chia luồng

Đoạn được `auto` khi đủ **tất cả**:

1. task có trong danh sách và đang ở mức `auto`;
2. ba lượt của model A giống nhau ở mọi trường, không trường nào là `other`, `unclear` hay `not_visible`;
3. model B trả lời `correct`;
4. hai nguồn ranh giới khớp (5.2);
5. thứ tự bước đúng chuỗi, nếu task có chuỗi cố định;
6. episode không bị `reject` ở các phép kiểm video và pose (số khung, pose hữu hạn, khung NaN, độ tin). Mức `flag` không chặn: 122/153 clip khay đang bị `flag`. Các phép này chạy **trước** khi gán nhãn; các phép kiểm về đoạn (`segment_count`, `segment_ambiguous`) không dùng ở đây vì chúng đọc kết quả của chính bước cắt.

Khi chấm cổng, bỏ qua điều kiện 1 và tính năm điều kiện còn lại. Còn lại là `review`. `reject` chỉ do người đặt. Mỗi đoạn ghi danh sách điều kiện đã trượt.

### 5.5 Ba mức chạy

| Mức | Model làm gì | Người làm gì |
|---|---|---|
| `shadow` (mặc định) | Chỉ ghi `step_labels.json`; không tạo `steps.parquet` | Không cần làm gì; dùng để đo |
| `assisted` | Ghi `steps.parquet`, mọi bước là `pending`, đã điền sẵn nhãn | Duyệt mọi bước, xem bước `review` trước |
| `auto` | Bước được tự nhận ghi `route = auto` | Duyệt bước `pending` và 5 % ngẫu nhiên của bước `auto` |

- Mức đặt **theo từng task**, ở `configs/data/egocentric-steps.yaml`. File này tách khỏi `egocentric.yaml` để không đổi phiên bản ngưỡng QA đang dùng. Code từ chối chạy mức `auto` nếu không có báo cáo cổng đạt, khớp mã băm của: danh sách từ, prompt, model và revision, ngưỡng. Đổi một thứ là phải chấm lại.
- Lùi tự động: gộp các mẫu kiểm 5 % kể từ khi mở. Có từ 35 mẫu trở lên mà cận dưới Wilson < 90 % thì lần chạy sau về `assisted`. Chưa đủ 35 mẫu mà đã có 2 mẫu sai thì cũng lùi.

## 6. Tập đáp án và metric

### 6.1 Tập đáp án

- 100 clip: 60 clip khay, 40 episode EgoDex (20 thuộc 10 task gắp và đặt đã ghim trong `egocentric.yaml`, 20 thuộc các task khác). 20 episode sau cần thêm một mục nguồn trong cấu hình, vẫn theo pin sha256 của ngoại lệ D2.
- Chia một lần theo clip, có hạt giống ghi lại: 20 clip để chỉnh (10 khay, 10 EgoDex), 80 clip để chấm.
- **Hai người** gán độc lập trên bảng tính trống, không thấy gợi ý của model hay mốc cũ. Người thứ ba, hoặc hai người cùng ngồi lại, chốt chỗ khác nhau.
- Báo độ đồng thuận giữa hai người (kappa cho từng trường, độ lệch mốc theo giây). Đây là trần thực tế: không đòi model tốt hơn mức hai người khớp nhau.
- Phần chấm chạy **một lần** cho mỗi cấu hình đã khóa. Trượt rồi sửa thì ghi rõ đây là lần chấm thứ mấy. Từ lần thứ ba phải có thêm clip mới.

### 6.2 Metric và ngưỡng

Ngưỡng là đề xuất, chưa có số đo nào đứng sau.

| Metric | Định nghĩa | `assisted` | `auto` |
|---|---|---|---|
| Ranh giới, tIoU | Trung bình trên các bước, so với tỉ lệ cố định trên cùng clip | Không kém tỉ lệ cố định | Không kém tỉ lệ cố định |
| Ranh giới, sai số | Tỉ lệ mốc lệch ≤ 0,3 giây | Báo số | ≥ 90 % |
| Độ đúng của đoạn tự nhận | Mọi trường đúng; cận dưới Wilson 95 % | ≥ 90 % | ≥ 95 % |
| Độ phủ | Đoạn tự nhận / tổng số đoạn | Báo số | ≥ 60 % |
| Bắt nhãn sai cố ý | Tỉ lệ bị chặn, theo từng loại; cách tính ngay dưới bảng | ≥ 80 % | ≥ 90 % |

- "Không kém" nghĩa là hiệu trung bình ≥ −0,01 tIoU. Chọn "không kém" thay vì "hơn", vì tỉ lệ cố định có thể đã sát trần trên clip khay; khi đó giữ luôn tỉ lệ cố định là đúng.
- Ngoài ra luôn báo: đúng theo từng trường, ma trận nhầm động từ, tỉ lệ nêu vật không có trong cảnh, tỉ lệ hai model cùng sai, giây mỗi đoạn.
- **Mốc so bắt buộc**: tỉ lệ cố định cho ranh giới; "nhãn theo thứ tự bước" cho nhãn. Báo cáo đặt hai mốc này cạnh model.
- **Nhãn sai cố ý**, ít nhất 30 mẫu mỗi loại, cấy vào nhãn đúng rồi đưa qua bước kiểm:

  | Loại | Ngưỡng tính trên |
  |---|---|
  | Đổi động từ, đổi vật, đổi tay | **Riêng model kiểm** (điều kiện 3 của 5.4) |
  | Hoán nhãn hai đoạn liền nhau | **Riêng model kiểm** |
  | Dời ranh giới 0,5–1 giây | Cả luật chia luồng |

  Phải tách như vậy vì trên clip khay, luật thứ tự bước (điều kiện 5) chặn được nhãn đổi động từ và nhãn hoán chỗ mà không cần model. Tính gộp thì một model kiểm vô dụng vẫn qua cổng. Báo cáo in cả hai số: riêng model, và cả luật.

### 6.3 Cần bao nhiêu mẫu

Để cận dưới Wilson 95 % đạt 95 %: 73 đoạn tự nhận không sai đoạn nào, khoảng 110 đoạn sai tối đa 1, 142 đoạn sai tối đa 2. Clip khay phần chấm có 50 clip, khoảng 150 đoạn; độ phủ 60 % cho 90 đoạn, nên **không được sai đoạn nào** ở mức phủ đó.

Các đoạn trong một clip không độc lập, nên con số Wilson hơi lạc quan. Báo thêm khoảng bootstrap theo clip bên cạnh. Cổng vẫn tính theo Wilson trên đoạn.

EgoDex phần chấm có 30 episode, chia cho nhiều task, nên **không task EgoDex nào mở `auto` ở đợt này**. Nó dùng để biết model có gán được động từ ngoài gắp và đặt hay không.

## 7. Tuyến teleop (DA-60)

- **Cắt bước bằng code**: đóng và mở tay lấy từ các chiều bàn tay của action; đi bộ lấy từ lệnh vận tốc đế. Đoạn đi bộ cách nhau dưới 0,5 giây (giả định) thì gộp. Chiều nào là tay, chiều nào là đế khai ở khóa `step_signals` trong file embodiment (với G1: nhóm `hand`; nhóm `base_velocity` và `turn`; trái hay phải theo tên chiều). `configs/embodiments/g1.yaml` là chuẩn. Tên nhóm trong `tray/export.py` khác và không dùng ở đây.
- **Năm bước mịn**, bốn mốc:

  | Bước mịn | Pha planner | Mốc bắt đầu, tín hiệu của bộ cắt | Bước thô |
  |---|---|---|---|
  | `reach` | `APPROACH_A`, `REACH`, `GRASP` | Đầu episode | `reach` |
  | `lift` | `LIFT` | Lệnh đóng tay đã ổn định | `carry` |
  | `carry` | `BACK_OFF`, `TURN`, `CARRY` | Đế bắt đầu chạy sau khi đóng tay | `carry` |
  | `lower` | `ARRIVE_B`, `LOWER` | Đế dừng | `place` |
  | `release` | `RELEASE`, `RETREAT` | Lệnh mở tay | `place` |

  Đáp án là thời điểm planner **vào** pha đầu của mỗi bước. Mốc `lift` có thể lệch vì planner chờ giữ chắc rồi mới nâng; phần chỉnh cho biết lệch bao nhiêu, và báo cáo ghi riêng từng mốc.
- **Nơi ghi**: `steps.parquet` cho từng episode trong thư mục làm việc của nguồn, cùng dạng với egocentric. Không đổi định dạng release.
- **Câu lệnh**: chuỗi bước của task khai trong `label-vocab.yaml`. Số sự kiện khớp chuỗi thì điền; không khớp thì episode bị `flag` và không điền bước nào.
- **Đáp án có sẵn từ synthetic**: chạy bộ cắt trên 1.301 episode synthetic khay có `phases`, so với pha planner đã ghi. Không cần người gán. Sau đó kiểm thêm 20 episode psi-data do người gán để biết có chuyển sang dữ liệu người lái được không.
- Mục tiêu: 90 % mốc lệch ≤ 0,3 giây; ≥ 95 % episode ra đúng số bước. Trên synthetic trước, psi-data sau, báo riêng.
- Kiểm trùng, kiểm câu lệnh và kiểm độ trễ action–state nằm trong DA-56, không lặp ở đây.

## 8. Tuyến synthetic (DA-60)

- **Bước lấy từ `phases`** của lượt sinh, ánh xạ sang động từ trong `label-vocab.yaml`. `label_source` là `rule`. 595 episode không có `phases` thì dùng bộ cắt của mục 7.
- **Ngưỡng QA theo nguồn**: `configs/data/qa-synthetic.yaml` riêng, hiệu chỉnh trên synthetic đã phát lại đạt.
- **Phát lại động lực học với synthetic chỉ ghi số đo**, không gắn cờ (`replay_dynamic`, `replay_success`). Bộ nạp cấu hình hiện chỉ nhận `flag`, `quarantine`, `reject`, nên cần thêm giá trị `record`: phép kiểm có mặt trong báo cáo, không ảnh hưởng quyết định. Thay quyết định 4/11/2026 cho riêng nguồn này [Đã chốt, Hiếu, 31/12/2026]. Teleop giữ như cũ.
- **Báo cáo đa dạng** cho mỗi release: phủ điều kiện (mức, hạt giống), phân bố độ dài, khoảng cách tới episode gần nhất. Chỉ báo, không chặn.

## 9. Đường đi và thứ tự

| Bước | Việc | Ai | Chờ gì |
|---|---|---|---|
| 1 | Bảng gán đáp án, danh sách từ, luật chọn mẫu | Hiếu, cùng Claude | Duyệt design |
| 2 | Gán 100 clip | Hai người, Claude không tham gia | Bước 1 |
| 3 | Code: nhãn, cắt đoạn, kiểm, chia luồng, bộ chấm; test bằng model giả | Hiếu, cùng Claude | Bước 1; làm song song bước 2 |
| 4 | Vòng thử model trên 20 clip chỉnh | Hiếu chạy GPU | Bước 2, 3 |
| 5 | Khóa cấu hình, chấm một lần trên 80 clip | Hiếu chạy GPU | Bước 4 |
| 6 | Mở `assisted` hoặc `auto` cho task khay, theo số | Hiếu quyết | Bước 5 |
| 7 | DA-60 | Hiếu, cùng Claude | DA-56 merge (cùng sửa `qa/checks.py`); danh sách từ của bước 1 |

DA-59 không sửa file nào của DA-56 nên chạy song song được.

## 10. Để người làm quyết

Tên hàm và cách chia module trong `ingest/egocentric/`; dạng file của bảng gán; cách gộp nhiều khung thành một ảnh; câu chữ của prompt (miễn là băm được); cách tính khoảng cách giữa hai episode.

## 11. Quyết định của Hiếu, 31/12/2026

| Mã | Câu hỏi | Quyết định |
|---|---|---|
| L1 | Hai người nào gán tập đáp án | Hiếu và một thành viên khác; **chưa có tên**, chặn bước 2 của mục 9 |
| L2 | Các ngưỡng ở mục 6.2 | [Đã chốt] Giữ như bảng, xem lại sau khi biết độ đồng thuận của hai người |
| L3 | Q-EGO-LIC: có dùng EgoDex ngoài việc chấm nội bộ không | [Đã chốt] Chưa, cho tới khi có câu trả lời về giấy phép |
| L4 | Có dùng từng bước làm mẫu train không, thay cho một mẫu mỗi clip | [Đã chốt] Chưa. Quyết sau lần chấm, bằng một thí nghiệm riêng: bước của clip khay chỉ dài khoảng 26 khung |

Ba lựa chọn khi viết, đã duyệt cùng bản này: tách `steps.parquet` thay vì ghi vào `segments.parquet`; bước `place` kéo tới cuối episode; ranh giới chỉ cần "không kém" tỉ lệ cố định.

## 12. Rủi ro

| Rủi ro | Cách xử lý |
|---|---|
| Model 4–8B vẫn không đủ đúng | Kết quả hợp lệ: ở lại `assisted`, ghi số. Bước sau mới tính tới fine-tune |
| Hai model cùng sai giống nhau | Đo tỉ lệ cùng sai; nhãn sai cố ý lộ bộ kiểm dễ dãi |
| Cách quay clip đổi làm tỉ lệ cố định hỏng | Lệch giữa hai nguồn ranh giới chuyển người; mẫu kiểm 5 % |
| Hai người gán không khớp nhau | Sửa định nghĩa động từ trên phần chỉnh trước khi gán phần chấm |
