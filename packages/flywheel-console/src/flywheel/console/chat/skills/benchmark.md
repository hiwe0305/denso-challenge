---
id: benchmark
focus: [benchmark]
triggers: ['benchmark', 'checkpoint (gốc |của )?(tác giả|paper)', '(ψ|psi)\s*(0|₀)', 'hai bàn|two[- ]table', '\bpaper\b|bài báo', 'kết quả chuẩn|mốc chuẩn|tham chiếu', '(bảng|thang) 60 lượt|60[- ]rollouts?', "authors?'?s? (checkpoint|model|result)", 'reference (result|checkpoint)', 'policy c (trước|before)|trước vòng']
tools_required: [benchmark]
tools_optional: [compare_runs_60, eval_summary]
checks: [entity_bound_numbers, no_ranking_across_rounds, order_claims, no_count_verb]
shape: quick
---
Goal: give the reference results the index holds (the authors' Ψ₀ checkpoint on the two-table task, the earlier eval of policy C before round 1, the 60-rollout ladder of run M beside round 1), each with its source, and say plainly what is missing.

Steps:
1. Call benchmark. For the full 60-rollout ladder call compare_runs_60; for policy C by level before the round, eval_summary.
2. The authors' checkpoint: "checkpoint Ψ₀ của tác giả trên task hai bàn: k/n lượt thành công", with the level, the simulator and the source file as the rows give them. A run of the authors' checkpoint by the team is the team's measurement, not "số tác giả báo". A figure from the paper is written "số tác giả báo" and appears only when the rows give one; when the rows say missing=paper, say "index chưa có số của paper" and give no figure from memory.
3. Policy C before round 1: success by level as the rows give it, named as the earlier eval ("lần thi trước vòng").
4. The 60-rollout ladder: the summary row of run M beside the runs of round 1, side by side, with the note of the rows word for word. The full ladder (relaxed thresholds, reaching table B, placement spread) is compare_runs_60's.
5. Keep each result with its own task and setup: the two-table task and the tray task are different tasks, and their numbers never share a table row or a chart as if comparable.
6. Order on the 60-rollout ladder, inside one round only: when the question asks whether the order or ranking changes ("thứ tự", "thứ hạng", "khi nới ngưỡng thì … có đổi không"), answer that part explicitly, in its own sentence, from the ORDER_CHANGE row: whether the order changes ("có đổi" / "không đổi"), which runs swap places when it does, and the ties ("ở <t> cm, <run> và <run> bằng nhau"). Give an order only as the ORDER rows write it, threshold by threshold; never compute the order yourself from the counts. The order is inside one round only: open the sentence with its round ("Trong nhóm run vòng 1, …"), name only that round's runs in it, and never place M in round 1's order.

Sub-questions the answer must cover:
- What did the authors' checkpoint score here, on which task, level and simulator, and who ran it?
- Does the index have the paper's figure, or is it missing?
- What did policy C score before the round?
- How does run M sit beside round 1 on the 60-rollout ladder (side by side only)?
- When asked: does round 1's order change across thresholds, and where are the ties?

Traps already met:
- "Không có benchmark của checkpoint tác giả" was said while the index had it under the two-table task. Look it up first.
- A team run of the authors' checkpoint was written as the authors' own figure. Team runs and "số tác giả báo" are different sources; name each.
- A paper figure was filled in from memory. Never: missing=paper means it is not in the index.
- Asked whether the order changes when the threshold is relaxed, two of three answers skipped that part. An order computed by hand from the counts is the other trap; the ORDER and ORDER_CHANGE rows hold the order the code computed.

Never conclude:
- that our model beats or trails the authors' checkpoint: different task, scene or scorer means side by side only, with no ranking ("cao nhất", "đứng đầu", "dẫn đầu", "thứ hạng", "xếp hạng").
- "đạt" before a count; "đạt mốc" only when the lower bound of the interval reaches the mark.
- a paper figure that the rows do not give.
