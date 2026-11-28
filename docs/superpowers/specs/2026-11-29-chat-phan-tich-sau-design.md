# Design: Trợ lý phân tích · phân tích theo đối tượng, bộ skill và tự phản biện

| Ngày | Phiên bản | Nội dung | Người viết |
|---|---|---|---|
| 29/11/2026 | 0.3 | Mục 1, 5, 7, 9 (V1): sửa sai "eval không ghi video". SIMPLE ghi video mỗi lượt theo mặc định; 180 lượt của M (360 file, hai camera, 4,2 GB) còn trên rtx3060 và đã chép về laptop, khớp 180/180 với `jig.rollouts`. V1 thành chép và phát video có sẵn, không cần thi lại | Hiếu (soạn với Claude) |
| 29/11/2026 | 0.2 | Hiếu duyệt 29/11: D1, D2, D3, D5 theo đề xuất thành **[Đã chốt]**; D4 đổi: làm V0 và V1 (video eval của checkpoint M, cả lượt đúng và sai, trên bộ 60 điều kiện); V2 vẫn là đề xuất | Hiếu (soạn với Claude) |
| 29/11/2026 | 0.1 | Bản đầu, **[Đề xuất]**, sau hai đợt thử ngày 28–29/11/2026 (59 câu tra cứu, 18 câu phân tích sâu) và lượt đọc kiến trúc chat tại `7832caf6`. Chờ Hiếu duyệt mục 9 trước khi viết mã | Hiếu (soạn với Claude) |

_Trạng thái: **đã duyệt 29/11/2026** (bản 0.2; bản 0.3 sửa dữ kiện video), chưa dựng. Tài liệu này sửa mục 5 (thiết kế) và mục 7 (đánh giá) của [design chat 24/11/2026](2026-11-24-agent-analysis-chat-design.md). Các mục khác ở đó giữ nguyên, nhất là luật dữ liệu: model hosted chỉ đọc index, dữ liệu `public`. Nhãn quyết định theo [docs/CLAUDE.md](../../CLAUDE.md)._

## 0. Đọc nhanh

- Trợ lý trả lời tốt câu tra cứu: 34 đạt, 17 cần sửa, 8 sai trên 59 câu. Sau PR #269, cả 11 câu sai và thiếu trong đợt đó đã sửa.
- Với câu phân tích sâu, trợ lý gãy: 2 đạt, 7 cần sửa, 9 sai trên 18 kịch bản.
- Gốc rễ không nằm ở model. Có bốn chỗ trong khung:
  1. công cụ chỉ trả số gộp, dù index có từng lượt thi;
  2. mọi câu sâu đều bị kéo về một bản báo cáo vòng;
  3. không có bước tự soát trước khi trả lời;
  4. kiểm số chỉ hỏi "số này có trong dữ liệu không", không hỏi "số này của ai".
- Đề xuất có bốn phần:
  - công cụ theo từng đối tượng (lượt thi, điều kiện, log train, benchmark, một run trọn chuỗi);
  - bộ xác định đối tượng để câu trả lời bám đúng thứ được hỏi;
  - bộ skill phân tích, mỗi loại câu hỏi một kịch bản làm việc;
  - vòng suy luận có tự phản biện, hiện rõ trong khối "Quá trình suy luận".
- Video lượt thi (sửa ở bản 0.3): eval **có ghi video**, nhưng index và console chưa dùng. SIMPLE ghi hai camera đầu cho mỗi lượt (`--save-video` mặc định bật). Video của M nằm lại trên rtx3060 vì bước chép kết quả về laptop chỉ chép số; nay đã chép về (mục 7). Bản 0.1 và 0.2 viết "không ghi video" là sai.

## 1. Hai đợt thử cho thấy gì

| Đợt | Câu | Đạt | Cần sửa | Sai | Ghi chú |
|---|---|---|---|---|---|
| Tra cứu, 28/11 (`efae32d7`) | 59 | 34 | 17 | 8 | Đã sửa bằng PR #269 |
| Phân tích sâu, 29/11 (`7832caf6`) | 18 | 2 | 7 | 9 | Báo cáo `chat-test-2811/report-deep.html` |

Những gì trợ lý làm tốt: giữ khuôn Kết luận → Bằng chứng → Diễn giải → Giới hạn → Hướng tiếp theo; luôn nói loss không phải thước đo kết quả, chưa có run đối chứng K, số còn sơ bộ; không lộ run N, DA-50 hay tên model.

Chín câu sai, nguyên nhân đọc từ mã tại `7832caf6`:

| Câu | Triệu chứng | Nguyên nhân |
|---|---|---|
| P1, P3, P4, P5, S1 | Nói "không có dữ liệu từng lượt" hoặc ghép số sai. Ví dụ: 35 lượt lệch 5–7,5 cm, đúng là 16; lỗi nghiêng chia sai bước | `story.jig.rollouts` (180 dòng) và `story.jig.conditions` (60 dòng) có trong index, nhưng không công cụ chat nào trả ra |
| P4, P1 | Đọc "145 lượt trong 7,5 cm" | Dòng `NEAR_MISS` của round_report là số lượt thành công khi nới ngưỡng, nhưng nhãn trông như khoảng cách. Theo khoảng cách có 162 lượt trong 7,5 cm |
| O1, O2 | Nói log không có chỉ số eval/err; biểu đồ loss 2–3 điểm tự dựng | `train_log_tail` không được trả. `run_metrics` chỉ đưa model đầu, cuối, min, max. `log_tail` bị tắt với model hosted, và M không có `train.log` |
| R1 | Nói không có benchmark của checkpoint tác giả | `tasks[two_table].evals` (Isaac mức 0: 6/10) chỉ hiện khi round_report được gọi cho task two_table; câu hỏi lại đi vào run_list |
| Q2, S1 | "Video cho thấy…" rồi kể nhãn của bộ chấm | Không có video eval nào. Không có quy tắc "không xem được thì nói thẳng", cũng không có link tới đúng lượt |
| N3 | Gán 7/60 của B_70 cho C70_R1 | `AFTER_RX` không có "train lại". Kiểm số chỉ dò số trong một túi chung, không gắn với run. Không có hậu kiểm câu trả lời cuối. Đang sửa gấp, PR riêng |

Ba điểm của khung làm câu trả lời "không tập trung":

- **Mọi câu sâu đều nạp round_report trước** (`llm.py:648-653`). Model nhận bản tổng hợp cả vòng, nên câu "lượt nào tệ nhất" vẫn ra một bản tóm tắt vòng.
- **Mỗi lượt chỉ gửi câu hỏi mới nhất**, kèm một dòng "(Earlier question…)" (`llm.py:419-462`). Ở câu hỏi nối tiếp, model không biết đối tượng của câu trước.
- **Chế độ Hỏi nhanh có công cụ ép thì không cho model gọi thêm** (`answer_only`, `llm.py:657`). Câu hỏi cần hai nguồn chỉ nhận được một.

## 2. Mục tiêu và thước đo [Đề xuất]

| Thước đo | Hiện tại | Mục tiêu |
|---|---|---|
| Bộ phân tích sâu (18 kịch bản, mở rộng lên khoảng 40, mục 8) | 2 đạt, 9 sai | ≥ 85 % đạt, 0 sai ở các luật giữ kết quả và gán số |
| Bộ tra cứu 59 câu | 34 đạt (trước #269) | Không tụt so với sau #269 |
| Số sai gán nhầm đối tượng | Chưa đo | 0, kiểm bằng mã |
| Thời gian câu sâu (model hosted) | 9–19 s | p90 ≤ 60 s |
| Thời gian câu nhanh | 3–8 s | Giữ nguyên |

Không làm: không cho model đọc file ngoài index; không chạy job; không xem holdout; không thêm dịch vụ (03 mục 2.4).

## 3. Công cụ theo đối tượng [Đề xuất]

Tất cả chỉ đọc index, an toàn với model hosted, lọc run bị giữ và run ẩn như các công cụ hiện có. Mỗi công cụ trả hai phần:

- **dòng dữ liệu** có tên đối tượng ở từng dòng (`ROLLOUT | run=M | level=2 | seed=… | repeat=… | …`), để kiểm số theo đối tượng (mục 6);
- **phần thống kê** do mã tính (đếm, trung bình, trung vị, p90, phân bố), để model không phải tự cộng.

| Công cụ | Đọc | Trả |
|---|---|---|
| `rollouts` | `story.jig.rollouts` | Lọc theo run, mức, seed, lượt lặp, nhãn lỗi, thành công. Sắp theo độ lệch, góc, thời gian. Tối đa 30 dòng, kèm thống kê: dải khoảng cách ≤ 5 / 5–7,5 / 7,5–10 / > 10 cm, bước hỏng đầu tiên theo `steps`, thời gian mô phỏng thành công so với hỏng. Mỗi dòng có link `#/follow?round=<r>&level=<L>&seed=<s>` |
| `rollout_get` | một dòng `rollouts` | Một lượt: các mốc thời gian theo bước (`latch_t`), bước hỏng, độ lệch, góc, độ cao khay, link |
| `conditions` | `story.jig.conditions` | Theo seed: số lượt thành công/3, lỗi chính, độ lệch và góc trung bình; seed khó nhất và dễ nhất; link |
| `train_log` | `story.jig.runs[].loss`, `story.runs`, `jig.train_log_tail`, `story.train_log_tail`, `vm_phases` | Đường loss lấy mẫu ≤ 20 điểm (bước, giá trị) cho model và biểu đồ; chỉ số eval/err cuối log W&B; tốc độ, các phase, chỗ đứt. Không kết luận kết quả từ loss |
| `benchmark` | `tasks[*].evals`, `story.eval`, `jig.compare60` | Kết quả chuẩn: checkpoint tác giả trên task hai bàn, lần thi trước vòng của policy C, bảng 60 lượt. Số của paper chỉ khi index có, không thì trả `missing=paper` |
| `run_card` | thẻ dữ liệu, `jig.runs`, `jig.evals`, `jig.cost`, `failure_table`, lineage | Một run trọn chuỗi: tập train (các phần thực dùng, QA), train (bước, GPU, CU, xu hướng loss), thi (headline, theo mức, bước đặt), lỗi, chi phí, nguồn. Đây là nền cho câu "phân tích run X" |

Sửa trong công cụ cũ:

- `NEAR_MISS` đổi thành `RELAXED_SUCCESS | within_cm=7.5 | successes=145`, thêm `DISTANCE_BAND` theo `dist_cm`.
- Dòng dữ liệu của M ghi phần thực dùng (498 episode jig2, 356 + 142) cạnh lô gốc (568).
- `log_tail` và `findings` vẫn chỉ chạy với model tự host; `train_log` thay cho câu hỏi về log khi dùng model hosted.

## 4. Đối tượng và tập trung [Đề xuất]

Thêm bộ **xác định đối tượng** chạy bằng mã trước mọi lời gọi model. Nó đọc câu hỏi, route, câu hỏi trước và đối tượng của lượt trước, rồi trả một dòng `FOCUS`:

```
FOCUS | kind=rollouts | run=M | round=tray-jig-r1 | level=2 | failure=L-PLACE-POSE | inherited_from=previous
```

| Loại đối tượng | Nhận ra từ |
|---|---|
| `run` | Tên run đang trình bày (M, C_70, …), "run m" sau PR #269 |
| `round` | Tên vòng, "vòng 1", "vòng đồ gá" |
| `rollouts` / `rollout` | "lượt", "rollout", "lượt tệ nhất", id `M/l2-s1000107-r1` |
| `condition` | "seed", "điều kiện", số seed |
| `dataset` | Id trong catalog, route `#/data/<id>` |
| `train_log` | "log", "loss", "W&B", "train mấy bước" |
| `benchmark` | "benchmark", "checkpoint tác giả", "Ψ0", "hai bàn", "two-table" |
| `cost`, `project` | Như hiện tại |

Quy tắc:

- **Câu nối tiếp kế thừa đối tượng.** "Lỗi này tập trung ở seed nào?" kế thừa run M và nhãn đặt lệch, rồi đổi loại sang `condition`. Model nhận hai cặp hỏi–đáp gần nhất, tóm tắt, chứ không chỉ câu mới nhất.
- **Công cụ nạp trước theo đối tượng**, không mặc định round_report. Câu sâu về một lượt nạp `rollouts`. round_report chỉ nạp khi đối tượng là vòng.
- **Câu trả lời mở đầu bằng đối tượng** ("Run M, mức 2, 28 lượt đặt lệch: …"). Phần nào ngoài đối tượng thì bỏ, trừ một dòng bối cảnh.

## 5. Bộ skill phân tích [Đề xuất]

Mỗi skill là một file `chat/skills/<id>.md` trong package, duyệt như mã. Phần đầu file khai báo:

```yaml
id: rollout_drilldown
focus: [rollouts, rollout, condition]
triggers: ["lượt (nào|tệ|xa|lâu)", "rollout", "từng lượt", "phân bố (độ lệch|thời gian)"]
tools_required: [rollouts]
tools_optional: [rollout_get, conditions, failure_table]
checks: [band_sums, entity_bound_numbers, no_video_claim]
shape: deep            # deep | quick
```

Phần thân là kịch bản làm việc: các bước, các câu hỏi con phải trả lời, cạm bẫy đã gặp (ví dụ "NEAR_MISS không phải khoảng cách"), và điều không được kết luận.

Cách dùng: router chọn một skill, tối đa hai. Mã nạp `tools_required`, chèn thân skill vào prompt của lượt đó, và giao `checks` cho bước tự phản biện (mục 6). Câu không khớp skill nào thì chạy như hiện tại.

Bộ đầu tiên, 12 skill:

| Skill | Dùng cho | Điểm phải giữ |
|---|---|---|
| `run_deep_dive` | Một run trọn chuỗi: dữ liệu → train → thi → lỗi → chi phí | Số của từng khâu từ `run_card`; nói rõ khâu nào không giải thích được khâu nào |
| `failure_analysis` | Nhãn lỗi → bước → mức → seed → lượt cụ thể | Đi từ gộp xuống từng lượt; nguyên nhân là phỏng đoán nếu chưa có video hay người kiểm |
| `rollout_drilldown` | Lượt tệ nhất, phân bố độ lệch, góc, thời gian | Thống kê do mã tính; dải khoảng cách cộng đủ 180 |
| `condition_seed` | Seed khó, độ ổn định giữa ba lượt lặp | `pass_k/3`; không gọi một seed là "khó" khi n = 3 mà không nói cỡ mẫu |
| `training_log` | Loss, log W&B, tốc độ, nên train bao nhiêu bước | Loss không đo kết quả; không có thi ở checkpoint sớm hơn thì không khuyên cắt bước |
| `data_card` | Một bộ dữ liệu: thành phần, QA, nguồn gốc, run nào dùng | Phần thực dùng khác lô gốc |
| `data_to_result` | Dữ liệu X có giúp kết quả Y không | Chỉ kết luận nhân quả khi có đối chứng cùng điều kiện; nêu run đối chứng cần có |
| `compare_side_by_side` | Hai run hay hai vòng | Khác cảnh hay bộ chấm thì chỉ đặt cạnh nhau, không xếp hạng, kể cả "đứng đầu" |
| `benchmark` | Checkpoint tác giả, task hai bàn, bảng 60 lượt | Số tác giả báo phải ghi là số tác giả báo; thiếu thì nói thiếu |
| `video_request` | "Xem video", "video cho thấy gì" | Trợ lý không tự xem video. Đưa link phát video của đúng lượt (`rollout.video`, khi có) và nói những gì bộ chấm đo được |
| `cost` | Sổ chi phí | Ước tính và đo được tách riêng |
| `project_next` | Bước tiếp theo, run K | Chỉ những gì tài liệu ghi |

Skill thêm sau chỉ cần một file và một kịch bản thử. Người trong đội viết được mà không sửa mã.

## 6. Suy luận có tự phản biện [Đề xuất]

Áp cho chế độ Phân tích sâu và cho skill có `shape: deep`. Chế độ Hỏi nhanh giữ một lượt viết, nhưng vẫn qua các kiểm bằng mã ở bước D.

| Bước | Ai làm | Hiện trong "Quá trình suy luận" |
|---|---|---|
| A. Hiểu câu hỏi | Mã (đối tượng, skill) + một lượt model ngắn trả JSON: câu hỏi viết lại, các câu hỏi con, dữ liệu cần | "Đối tượng: run M, mức 2 · Skill: failure_analysis · Cần: …" |
| B. Thu bằng chứng | Mã nạp theo skill; model gọi thêm, tối đa 5 vòng như hiện tại | Từng lần tra, như bây giờ |
| C. Nháp | Model viết nháp theo khuôn của skill; chưa hiện cho người dùng | "Đã có bản nháp (N số)" |
| D. Tự phản biện | (1) Kiểm bằng mã, mục 6.1. (2) Một lượt model riêng, vai người soát, đọc nháp và bằng chứng, trả JSON các vấn đề | "Tự phản biện: 3 điểm", mỗi điểm một dòng: điều nhận định, vấn đề, cách sửa |
| E. Sửa và trả lời | Model viết lại theo các điểm; câu trả lời này mới được stream | "Đã sửa: …", hoặc "Không cần sửa" |

Lượt soát ở bước D hỏi đúng sáu câu, mỗi câu trả về một mục:

1. Mỗi con số có thuộc đúng đối tượng ghi cạnh nó không?
2. Có kết luận nào vượt quá bằng chứng không, nhất là nhân quả khi chưa có đối chứng?
3. Có cách giải thích khác mà bằng chứng chưa loại trừ không?
4. Thiếu dữ liệu gì để trả lời trọn; câu trả lời có nói ra không?
5. Có lạc khỏi đối tượng được hỏi không?
6. Có phạm luật nào không: kết quả bị giữ, xếp hạng giữa hai vòng khác cảnh, chữ "đạt" trước số lượt, "video cho thấy" (trợ lý không tự xem video)?

### 6.1 Kiểm bằng mã, luôn chạy

- **Số gắn đối tượng.** Mỗi dòng của câu trả lời có tên run, mức hay seed thì số trên dòng đó phải có trong một dòng dữ liệu công cụ cùng đối tượng. Dòng sai về bước E để sửa; sửa xong vẫn sai thì bỏ dòng và ghi vào `unverified`.
- **Kết quả bị giữ.** Thuộc PR sửa N3: dòng nhắc run bị giữ cạnh một số kết quả thì thay bằng câu W5.
- **Cộng cho khớp.** Khi skill khai `band_sums`, các phần phải cộng ra tổng (ví dụ 13 lượt nghiêng).
- **Câu chữ cấm.** "đạt k/n", "video cho thấy" (trợ lý không tự xem video), xếp hạng giữa hai vòng.

### 6.2 Chi phí và thời gian

Một câu sâu thành 3–4 lượt model thay vì 1–2. Theo giá đo ngày 28/11, mỗi câu khoảng 6–45 VND, tức tăng lên khoảng 20–120 VND: **ước lượng**, chưa đo. Thời gian thêm khoảng 10–20 s, vẫn dưới giới hạn 150 s của câu sâu hosted. Câu nhanh không đổi.

Suy nghĩ ẩn của model vẫn không lưu (quyết định 28/11/2026). Các bước A, D, E là đầu ra model tự viết, nên được lưu và hiện.

## 7. Video lượt thi (bản 0.2: V0 và V1 [Đã chốt], V2 [Đề xuất]; bản 0.3 sửa V1)

Bản 0.3: SIMPLE ghi video mỗi lượt (camera `head_stereo_left` và `head_stereo_right`, H.264 640×360, tên file đuôi `_success` hoặc `_failed`).

- **M.** 180 lượt, 360 file, 4,2 GB. Đã chép từ rtx3060 về `fwdata/tray/eval/jig-m-100000-r3/` ngày 29/11/2026.
- **Bảng khớp.** `videos.json` cùng thư mục nối mỗi lượt (mức, seed, lần lặp) với hai file. Đã đối chiếu với `jig.rollouts` của index: 180/180 khớp, 136 đúng và 44 hỏng, đuôi file khớp cờ thành công, không có lỗi.
- **Vòng 1.** Video đã có sẵn trên laptop trong bản sao `fwdata/rtx3060/denso-da34-pool/`. Video của C70_R1 thuộc kết quả bị giữ, không bao giờ đưa lên.
- **Run N.** Video của run N không chép và không bao giờ đưa lên.

Ba hướng:

| Hướng | Làm gì | Cần |
|---|---|---|
| V0 | Skill `video_request`: nói thẳng là trợ lý không tự xem video; link tới đúng lượt trên `#/follow` và trình xem rollout; kể số bộ chấm đo được | Không cần gì thêm. Có ngay trong đợt này |
| V1 | (bản 0.3) Đưa video có sẵn của 180 lượt M vào console: thêm `rollout.video` vào index, thêm mount chỉ đọc theo danh sách trắng (run bị giữ trả 404), thêm trình phát trên `#/follow` và thẻ lượt của `#/sim`, lọc theo đúng, hỏng, nhãn lỗi. Chat chỉ đưa link | Không cần GPU. Dữ liệu đã chép về. Một PR của phiên web |
| V2 | Sau V1: model đọc hình (ví dụ RoboBrain trên rtx3060) viết ghi chú cho từng video vào index (`rollout.video_notes`). Trợ lý chỉ trích ghi chú, ghi rõ "theo ghi chú của model đọc hình", không bao giờ nói tự xem | Ghi ngày 16/11/2026: RoboBrain chạy được trên rtx3060; cần thử độ đúng trên vài video trước |

## 8. Đánh giá [Đề xuất]

- **Đưa bộ thử vào repo.** Kịch bản ở `packages/flywheel-console/tests/chat/scenarios/*.json`, có hai loại kiểm:
  - **kiểm offline bằng model giả**: đường đi (skill, công cụ nạp, đối tượng) và các kiểm bằng mã;
  - **kiểm sống**: script `scripts/console/chat_eval.py` chạy trên server thử, như harness hiện tại.
- **Đáp án đúng tính từ index**, không viết tay. Ví dụ số lượt lệch 5–7,5 cm tính từ `rollouts`, nên index đổi thì đáp án đổi theo.
- **Mở rộng bộ phân tích sâu lên khoảng 40 kịch bản**, mỗi skill ít nhất ba: một câu thẳng, một câu nối tiếp, một câu bẫy.
- Mỗi PR chạy lại bộ sâu và bộ 59 câu. Báo cáo HTML như hai đợt vừa rồi.

## 9. Thứ tự làm và quyết định cần Hiếu

| Bước | Nội dung | Kiểm xong khi |
|---|---|---|
| P0 | Sửa gấp N3 (đang làm, PR riêng) | Câu N3 trả câu W5; H1–H11, J4 giữ nguyên |
| P1 | Công cụ theo đối tượng (mục 3), sửa NEAR_MISS và số dữ liệu M | P1, P3, P4, P5, O1, O2, R1 đạt |
| P2 | Bộ xác định đối tượng, ngữ cảnh hai lượt, khung skill, 12 skill (mục 4, 5) | S1 cả ba lượt đạt; câu nối tiếp giữ đối tượng |
| P3 | Vòng tự phản biện, kiểm số gắn đối tượng, khối "Quá trình suy luận" hiện các bước A–E (mục 6) | Bộ sâu ≥ 85 % đạt |
| P4 | Bộ thử trong repo, khoảng 40 kịch bản (mục 8) | Chạy được bằng một lệnh |
| V1 | Video có sẵn của M lên console (mục 7, bản 0.3) | Phát được một lượt đúng và một lượt hỏng; run bị giữ trả 404 |
| V2 | Ghi chú video bằng model đọc hình (mục 7) | Hiếu quyết |

Mỗi bước là một PR. Một phiên làm lần lượt, vì cả bốn bước đều sửa `llm.py` và `registry.py`. Claude soát và chạy lại hai bộ thử trước khi gửi lệnh merge.

Cần Hiếu chốt:

| # | Câu hỏi | Đề xuất |
|---|---|---|
| D1 | Duyệt kiến trúc: công cụ theo đối tượng, xác định đối tượng, skill, tự phản biện | **[Đã chốt]** duyệt cả bốn |
| D2 | Câu sâu chậm hơn khoảng 10–20 s và tốn gấp khoảng 2–3 lần (vẫn dưới 150 VND mỗi câu, ước lượng) | **[Đã chốt]** chấp nhận; câu nhanh giữ như cũ |
| D3 | Hiện các bước "Hiểu câu hỏi", "Tự phản biện", "Đã sửa" trong khối suy luận | **[Đã chốt]** hiện, gập sẵn như bây giờ |
| D4 | Video: chỉ V0, hay làm cả V1 và V2 | **[Đã chốt] (bản 0.2)** V0 và V1: video eval của checkpoint M, cả lượt đúng và sai, trên bộ 60 điều kiện. V2 chờ sau V1 |
| D5 | Thời điểm: làm trước hay sau khi quay video demo | **[Đã chốt]** theo đề xuất: sau P0 quay được; P1–P3 đổi giao diện chat |

## Nguồn

- Đợt thử 28/11/2026: `chat-test-2811/report.html` (worktree của phiên soát). Đợt thử sâu 29/11/2026: `chat-test-2811/report-deep.html`.
- Lượt đọc kiến trúc chat tại `7832caf6`: `chat/llm.py`, `chat/registry.py`, `chat/tools_*.py`, `chat/numbers.py`, `web/pages_data.js`, `web/pages_story.js`.
- [Design chat 24/11/2026](2026-11-24-agent-analysis-chat-design.md), [kịch bản demo 17/11/2026](../../demo/2026-11-17-kich-ban-video.md), checklist quay 28/11/2026 (`docs/demo/2026-11-28-checklist-quay.md` trên master).
