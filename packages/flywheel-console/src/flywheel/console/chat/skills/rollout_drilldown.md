---
id: rollout_drilldown
focus: [rollouts, rollout, condition]
triggers: ['lượt (nào|tệ|xa|lâu|nhanh|gần)', '\brollouts?\b', 'từng lượt', 'phân bố (độ lệch|thời gian|góc|khoảng cách)', 'bao nhiêu lượt.{0,30}(lệch|trong khoảng|ngoài|nằm|cm)', '\d+([,.]\d+)?\s*(–|-|đến|tới)\s*\d+([,.]\d+)?\s*cm', '(lượt|rollout).{0,30}(bao lâu|thời gian)', 'thời gian mô phỏng', '(xa|gần|lâu|nhanh) nhất', 'lệch \d+([,.]\d+)?\s*(–|-|đến|tới)\s*\d', '(độ lệch|góc xoay|góc lệch) của (các |từng |mỗi )?lượt', 'dải khoảng cách', '(worst|farthest|slowest|fastest) (rollout|run|episode)', 'distance (band|distribution)', '\b[A-Z]\w*/l\d-s\d{7}-r\d\b']
tools_required: [rollouts]
tools_optional: [rollout_get, conditions, failure_table]
checks: [band_sums, entity_bound_numbers, no_video_claim, no_count_verb]
shape: deep
---
Goal: answer about single rollouts and their spread (the worst one, distance, yaw, simulated time) with statistics the code computed on the whole filtered set, never sums or means the model works out itself.

Steps:
1. Call rollouts with the filters the question gives (run, level, seed, repeat, failure, success) and the sort it implies: distance for "xa nhất" / "lệch nhiều", yaw for "góc", simulated time for "lâu nhất" / "bao lâu". One rollout by id goes to rollout_get.
2. Open with the object: "Run M, mức 2, <k> lượt đặt lệch: …". Read a filtered count against its scope: matching k of scope n is written "k/n", never "k/k".
3. Distance: use the distance bands ("≤ 5 cm", "5–7,5 cm", "7,5–10 cm", "> 10 cm"). They add up to the rollouts of the filter (and say how many have no distance). Give the total next to the bands.
4. Worst or extreme rollouts: list at most five, each with run, level, seed, repeat, outcome, distance (cm), yaw (độ), simulated time (s) and the first failed step, as a table when there are three or more. Ids exactly as the rows give them, digits only: "seed 1000107".
5. Time: the mean and median simulated time of successes beside those of failures, as the code gives them ("thời gian mô phỏng", seconds of simulation, not wall time).
6. Give the follow link of a named rollout when the row has one; do not describe what its video shows.

Sub-questions the answer must cover:
- Which rollouts, under which filter, out of how many?
- How do they spread over the distance bands, and does the spread add up to the total?
- Which step failed first, at which level?
- How long did successes and failures take in simulation?

Traps already met:
- The relaxed-success row was read as a distance: it counts successes when the placing threshold is relaxed, not rollouts within that distance. Rollouts within a distance come from the distance bands only.
- A band count was made up by adding rows by hand and came out wrong. Quote the code's band counts.
- "Không có dữ liệu từng lượt" was said while the rollouts lookup had every rollout. Look it up before saying data is missing.
- A seed was written with thousands separators ("1.000.107"). Ids are digits only.
- Every misplaced rollout was said to end farther than 5 cm, while the band "≤ 5 cm" held some of them. A misplaced rollout can sit within 5 cm with its yaw off. Never write "cả N lượt" or "tất cả" with a distance unless the bands show every rollout on that side.

Never conclude:
- a cause of a single bad rollout from its numbers alone; say what the scorer measured.
- what the video shows: "trợ lý không tự xem video".
- that one rollout stands for its seed or level.
