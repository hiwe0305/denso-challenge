---
id: condition_seed
focus: [condition]
triggers: ['\bseeds?\b', 'điều kiện (nào|khó|dễ|thi)', 'cả (3|ba) (lượt|lần)', 'lượt lặp|lần lặp', '(ổn định|dao động) (giữa|qua|của)', 'pass_?k', 'tập trung ở (seed|điều kiện|đâu)', '(hardest|easiest|stable|unstable) (seed|condition)s?', 'across (the )?(three )?repeats', '\b\d{7}\b']
tools_required: [conditions]
tools_optional: [rollouts, rollout_get]
checks: [entity_bound_numbers, band_sums, no_count_verb]
shape: deep
---
Goal: answer about conditions (seeds): which are hard or easy, how stable a seed is across its three repeats, and where failures concentrate, always with the sample size in view.

Steps:
1. Call conditions with the run and level the question gives. A question that names one seed may also need rollouts filtered on that seed for its three repeats.
2. Per seed, write successes as "k/3 lượt thành công" ("pass_k/3"), the main failure in words, mean distance and yaw. Seeds exactly as the rows give them, digits only.
3. The spread by level: how many conditions succeeded in all three, two, one or none of their repeats ("cả 3 lượt", "2/3", "1/3", "không lượt nào"). These add up to the conditions of that level; give the total beside them.
4. Hard and easy: list the seeds with 0/3 and those with 3/3, each with its level. Use "khó" or "dễ" only together with the sample size: "seed 1000107: 0/3 lượt thành công (chỉ 3 lượt, cỡ mẫu nhỏ)".
5. Stability: a seed with mixed outcomes (1/3 or 2/3) is "không ổn định giữa các lượt lặp"; say what differs between its repeats only from the rows (distance, yaw, failed step).
6. Give the follow link of a seed when the row has one.

Sub-questions the answer must cover:
- How many conditions per level, and how do they spread over 3/3, 2/3, 1/3, 0/3?
- Which seeds fail all three repeats, which pass all three?
- Is a seed's outcome stable across repeats?
- How small is the sample behind each "khó" or "dễ"?

Traps already met:
- A seed was called "khó nhất" from 0/3 with no word on n = 3. Three repeats cannot separate a hard seed from bad luck; say so.
- Seeds were written with thousands separators. Digits only.
- A failure count of one level was read against all rollouts. Read it against the rollouts of that level.

Never conclude:
- that a seed is hard or easy without the sample size.
- why a seed fails (the scene, the start pose) unless the rows say it; at most a guess marked as one.
- a ranking of seeds as a verdict on the model; seeds are conditions, not results.
