---
id: compare_side_by_side
focus: [run, round]
triggers: ['so sánh', '\bso với\b', 'khác (gì|nhau|biệt)', 'cạnh nhau', '\bvs\.?(?!\w)|\bversus\b', '\bcompar(e|ed|ing|ison)\b', '(hai|2|các) (run|vòng)', 'giữa .{1,30} và ', '(hơn|kém) (gì|bao nhiêu)|(tốt|kém|cao|thấp) hơn', '(compare|so sánh).{0,40}\b(with|and|và|với)\b', 'xếp hạng|thứ hạng|đứng đầu|dẫn đầu|tốt nhất', '(thứ tự|thứ hạng).{0,30}(đổi|giữ nguyên)|order (change|stay)s?|ranking change', 'better than|worse than|which (run|round) is']
tools_required: [rounds_side_by_side]
tools_optional: [compare_runs_60, pair_comparisons, failure_table, round_report, run_compare]
checks: [no_ranking_across_rounds, order_claims, entity_bound_numbers, no_count_verb, no_causation]
shape: deep
---
Goal: put two runs or two rounds side by side, each with its own numbers, and say what differs between them so the reader knows how far the numbers can be compared.

Steps:
1. Decide first whether the two share a round. Same round (same scene, eval set and scorer): the numbers can be compared, and the paired comparisons (pair_comparisons) say whether a difference is real. Different rounds, or a different scene or scorer: the numbers only sit side by side.
2. Open with what is compared and how: "M (vòng đồ gá) và C_70 (vòng 1) khác cảnh và bộ chấm, nên chỉ đặt cạnh nhau: …".
3. Table: one column per run or round, named once in the header; one row per measure; each cell its value only ("k/n (x %)"). For run M beside round 1 on 60 rollouts, compare_runs_60 gives the ladder; copy its cells and end with its note word for word.
4. What differs: scene, eval set, scorer, training steps, data, as the rows give them, in a short list under the table.
5. Inside one round: the highest count may be named with its number ("<run> có số lượt thành công cao nhất vòng 1: k/n"), and when the intervals overlap say the runs cannot be told apart. Never "tốt nhất".
6. Across rounds: no ranking. At most a hedged comparative outside the 60-rollout ladder: "M có tỉ lệ cao hơn …, nhưng hai vòng khác cảnh và bộ chấm nên chỉ đặt cạnh nhau". For the 60-rollout ladder the answer rules above allow no comparative at all, and they win.
7. Order inside one round: when the question asks whether the order or ranking changes ("thứ tự", "thứ hạng", "khi nới ngưỡng thì … có đổi không"), answer that part explicitly, in its own sentence, from the ORDER_CHANGE row: whether the order changes ("có đổi" / "không đổi"), which runs swap places when it does, and the ties ("ở <t> cm, <run> và <run> bằng nhau"). Give an order only as the ORDER rows write it, threshold by threshold; never compute the order yourself from the counts. The order is inside one round only: open the sentence with its round ("Trong nhóm run vòng 1, …"), name only that round's runs in it, and never place M in round 1's order.

Sub-questions the answer must cover:
- Do the two share a scene, eval set and scorer?
- What is each one's own number on each measure?
- What differs between them besides the result?
- Inside one round: can the intervals tell them apart?
- When asked: does the order inside one round change across thresholds, and where are the ties?

Traps already met:
- "M vẫn đứng đầu ở mọi ngưỡng … thứ hạng không đổi" across two rounds. Ranking words across rounds are wrong even with a hedge: "cao nhất", "đứng đầu", "dẫn đầu", "thứ hạng", "xếp hạng", "tốt nhất".
- A number of one run was written next to another (a count of C_70 given to M). Each number stays on its own run.
- Bars of two rounds were drawn in one chart. One chart holds the runs of one round, except the 60-rollout ladder chart the answer rules allow.
- A difference between two rounds was written as a gain ("tăng X điểm").
- Asked whether the order changes when the threshold is relaxed, two of three answers skipped that part. An order computed by hand from the counts is the other trap; the ORDER and ORDER_CHANGE rows hold the order the code computed.

Never conclude:
- a ranking or a verdict across rounds with a different scene or scorer.
- that one run is "tốt hơn" or "better" across rounds.
- why one did better, without a control run on the same conditions.
- "đạt" before a count; "đạt mốc" only when the lower bound of the interval reaches the mark.
