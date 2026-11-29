---
id: project_next
focus: [project]
triggers: ['bước tiếp theo', '(tiếp theo|sắp tới) (là|làm|nên|sẽ)', 'nên làm gì|làm gì tiếp|việc nên làm', '\brun k\b|đối chứng k\b', 'kế hoạch|lộ trình|roadmap', 'tình hình dự án|diễn tiến|tiến độ dự án', 'dự án.{0,30}(làm được|đã làm|tới đâu|đến đâu)', 'next steps?', "what('s| is| comes)? next|comes next", '(project|plan) status']
tools_required: [project_status]
tools_optional: [loop_proposals, round_report]
checks: [entity_bound_numbers, no_causation, no_count_verb]
shape: quick
---
Goal: say where the project stands and what comes next, only as far as the documents in the index record it. The assistant does not plan; it reports the plan.

Steps:
1. Call project_status. For the options a round itself lists, round_report (its OPTION rows); for the flywheel loop's data budget, loop_proposals.
2. Where it stands: the latest presented result with its numbers, and the dated timeline the rows give. Dates as the rows write them.
3. What comes next: only the NEXT and OPTION rows, as written, each named as a step the documents give ("theo tài liệu, bước tiếp theo là …"). When there are none, say "tài liệu chưa ghi bước tiếp theo" and stop.
4. Run K: say what the documents say about it (a planned control run, what it would compare, whether it has run). If the rows do not mention it, say the index has nothing on it.
5. Never offer a ticket, intervention or run that the rows mark as closed, handled or done.
6. A step the user proposes that the documents do not list: say the documents do not list it; do not judge it.

Sub-questions the answer must cover:
- What is the latest presented result?
- What has been done, by date?
- What do the documents give as the next steps, and which control run is planned?
- What does the index not have yet?

Traps already met:
- Next steps were invented to round off an answer. Only the NEXT and OPTION rows count.
- A control run was given as "Việc nên làm" in answers that never asked what to do. This skill answers questions about what comes next; other questions get no next-step line.
- A planned run was written as if it had already run.

Never conclude:
- a step the documents do not record, a date they do not give, or a promise about results.
- that a planned run will help: without its result there is nothing to claim.
- anything about a run whose result is not presented: write only the sentence the tool gives.
