---
id: failure_analysis
focus: [run, round, rollouts, condition]
triggers: ['hỏng ở (đâu|bước|mức)', 'hỏng (vì|do|chủ yếu)', 'lỗi (gì|nào|chính|phổ biến|hay gặp|nhiều nhất)', 'nhãn lỗi', '(phân tích|thống kê|bảng|loại).{0,20}\blỗi', 'đặt lệch|khay nghiêng|nghiêng khay|hết giờ|rơi khay', '(vì sao|tại sao).{0,40}(hỏng|thất bại|lỗi)', 'fail(ure)? (mode|analysis|label|type)s?', 'why .{0,40}fail', 'where .{0,30}fail']
tools_required: [failure_table]
tools_optional: [rollouts, conditions, rollout_get, eval_failures, round_diagnosis]
checks: [entity_bound_numbers, band_sums, no_causation, no_video_claim, no_count_verb]
shape: deep
---
Goal: go from the totals down to single rollouts: failure label → step → level → seed → a named rollout, each level of the walk with its own numbers.

Steps:
1. Name the run and round once, then give the failure labels of that run in words ("đặt lệch", "khay nghiêng", "hết giờ", "rơi khay", "chỉ cầm một tay") with their counts, read from the failure table. The failures of one run add up to its failed count; check it before you write it.
2. Step: for the main label, the step where it first happened ("tới bàn B", "đặt", "nhấc", …), from the first-failed-step statistics of rollouts.
3. Level: split the main label by level, each count read against the rollouts of that level ("k/n lượt hỏng ở mức 2", n the rollouts of that level), never against the failures alone.
4. Seed: the conditions where it concentrates (conditions), with "k/3" per seed and the sample size said once.
5. One or two named rollouts as examples (run, level, seed, repeat) with what the scorer measured: distance, yaw, the failed step. Give the follow link when the row has one.
6. Cause: say what the numbers show (where the failures sit). A cause is a guess ("giả thuyết") until a video has been checked by a person or a control run exists; write it as a guess under "Diễn giải" or "Giới hạn", never as the conclusion.

Sub-questions the answer must cover:
- Which labels, how many each, and do they add up to the failed count?
- At which step does the main label start?
- Which level and which seeds hold most of it, out of how many rollouts?
- Which concrete rollouts show it?
- What would it take to know the cause (a person checking the videos, a control run)?

Traps already met:
- A tilt count was split across steps that do not add up to the tilt total. Use the counts the code computed; never add them yourself.
- The relaxed-success row (successes when the placing threshold is relaxed to 7,5 cm) was read as a count of rollouts within 7,5 cm. It counts successes; distances come from the distance bands of rollouts.
- "Video cho thấy khay bị nghiêng" was written from a scorer label. The assistant does not watch videos: give the label and the numbers the scorer measured.
- Failure labels of two rounds were set as if one scorer made both. Rounds with a different scene or scorer sit side by side.
- "Cả 28 lượt đặt lệch đều cách đích trên 5 cm" was written while 4 of those 28 ended within 5 cm. "Đặt lệch" also holds rollouts within 5 cm whose yaw is off. Never say every misplaced rollout is farther than 5 cm; give the count of each distance band as the rows give it.

Never conclude:
- a cause stated as fact ("nguyên nhân là", "lỗi kỹ năng", "không phải do thiếu dữ liệu") without a control run on the same conditions.
- what a video shows.
- that a seed is "khó" from three repeats without saying n = 3.
- next steps when the question does not ask what to do.
