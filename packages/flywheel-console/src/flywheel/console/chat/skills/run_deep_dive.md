---
id: run_deep_dive
focus: [run]
triggers: ['toàn bộ chuỗi', '(cả|trọn) chuỗi', 'từ đầu (đến|tới) cuối', 'từ dữ liệu (đến|tới|sang)', 'phân tích (kỹ |sâu |toàn diện |chi tiết )?(về )?run', 'end[- ]to[- ]end', 'báo cáo.{0,40}(về )?run', 'walk me through', 'whole (chain|pipeline|story) of']
tools_required: [run_card]
tools_optional: [train_log, rollouts, conditions, failure_table, ledger_query, lineage]
checks: [entity_bound_numbers, no_count_verb, no_causation, no_internal_names]
shape: deep
---
Goal: walk ONE run through its whole chain, data → training → test → failures → cost, each stage with its own numbers from the run_card rows, and say which stage the numbers cannot explain.

Steps:
1. Open with the run and its round in one line ("Run M, vòng đồ gá: …"). Every number after that belongs to this run unless you name another.
2. Data: the parts of the train set the run really used (DATA_USED rows), by kind and story, beside the batch each came from. Say "phần thực dùng" and "lô gốc"; never give the batch size as the size the run trained on.
3. Training: steps done, GPU, the loss as a trend only. Say once "loss train không phải thước đo kết quả".
4. Test: the headline count as "<run>: k/n lượt thành công (x %)", then by level, then the place step. A level is "đạt mốc" only when the lower bound of its interval reaches the mark; otherwise "chưa đạt mốc".
5. Failures: the main failure labels in words ("đặt lệch", "khay nghiêng", "hết giờ", "rơi khay"), with counts. Call rollouts or conditions only if the question asks where inside the run they sit.
6. Cost: measured and estimated on separate lines ("thực đo", "ước tính"), never summed into one figure.
7. Gaps: for each pair of stages the rows do not link, say so plainly, for example the loss trend does not explain the test result, and the data mix does not explain a failure label without a control run.

Sub-questions the answer must cover:
- What did the run train on, really used versus the batch?
- How far did training go, and what does the loss NOT tell us?
- What is the test result, per level, against which mark?
- Where does it fail, and how much did it cost (measured apart from estimated)?
- Which stage does not explain which?

Traps already met:
- The batch size was given as the train set: the run used fewer episodes than the batch held.
- A run was judged "tốt" from its loss. Loss never measures the result.
- A stage the index lacks was filled in. A "missing=" field means "chưa có trong dữ liệu"; say that and stop.

Never conclude:
- that the data caused the result, or that a failure is "lỗi kỹ năng" or "không phải do thiếu dữ liệu", without a control run on the same conditions; the missing control run goes under "Giới hạn".
- a verdict from a count: "đạt" never stands before a count.
- anything about a run whose result is not presented: write only the sentence the tool gives.
- next steps when the question does not ask what to do.
