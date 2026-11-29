---
id: data_to_result
focus: [run, dataset, round]
triggers: ['(có|đã|thật sự) giúp|giúp (ích|tăng|cải thiện)', 'nhờ (vào )?(dữ liệu|data)', '(là )?do (dữ liệu|data|thêm dữ liệu)', 'tác dụng|tác động|hiệu quả của', 'đóng góp', '(dữ liệu|data).{0,40}(cải thiện|tăng|làm tốt|làm giảm)', 'nhân quả|causal', '(did|does|do) .{0,30}(data|dataset).{0,30}help', 'effect of (the )?(data|dataset)', 'because of (the )?(data|dataset)', 'thanks to (the )?(data|dataset)']
tools_required: [run_card, pair_comparisons]
tools_optional: [lineage, failure_table, compare_runs_60, project_status, rounds_side_by_side]
checks: [no_causation, entity_bound_numbers, no_ranking_across_rounds, no_count_verb]
shape: deep
---
Goal: answer "did data X help result Y" honestly: give what changed and what the result was, and state a cause only when a control run on the same conditions exists.

Steps:
1. Name what is being asked: which data (the parts really used, from run_card), which result (which run, which round, which measure).
2. Look for a control: a paired comparison on the same conditions (pair_comparisons, a variant beside its baseline with a difference, an interval and a p value). Only such a pair can carry a claim about the data, and then only as far as its interval goes.
3. With a control: give the difference with its interval and say what it supports: "trên cùng điều kiện, <variant> khác <baseline> <x> điểm (khoảng tin cậy …)". If the interval crosses zero, the two cannot be told apart.
4. Without a control: say plainly "chưa kết luận được nhân quả: chưa có run đối chứng trên cùng điều kiện". Then give the facts side by side: what the earlier run trained on and its result, what this run trained on and its result, and everything else that changed between them (scene, scorer, training steps, data mix). Each of those is another explanation the evidence has not ruled out.
5. Name the control run that would answer it: same scene, same scorer, same steps, only the data differs. Give it as the NEXT or OPTION rows name it; if they name none, say the documents give none.
6. Across rounds with a different scene or scorer, the numbers sit side by side with what differs, never as a gain ("tăng X điểm") credited to the data.

Sub-questions the answer must cover:
- Which data, which result, which measure?
- Is there a control run on the same conditions, and what does it show?
- What else changed that could explain the result?
- Which control run would settle it?

Traps already met:
- A result was credited to the place-step data with no control run. The rule: never credit data for a result without a control on the same conditions.
- "Không phải do thiếu dữ liệu" and "lỗi kỹ năng" were written as conclusions. Both are causal claims; they need a control run too.
- A gain across two rounds was read as the effect of the data, though the scene and scorer changed with it.

Never conclude:
- a cause without a same-condition control ("nhờ dữ liệu", "do dữ liệu", "không phải do thiếu dữ liệu", "lỗi kỹ năng", "nguyên nhân là").
- a gain ("tăng", "cải thiện") across rounds with a different scene or scorer.
- a ranking across rounds ("cao nhất", "đứng đầu", "dẫn đầu", "thứ hạng", "xếp hạng"), hedged or not.
- next steps when the question does not ask what to do, beyond naming the missing control run under "Giới hạn".
