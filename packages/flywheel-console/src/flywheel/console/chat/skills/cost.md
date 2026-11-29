---
id: cost
focus: [cost]
triggers: ['chi phí', '\bcu\b|compute units?', 'tốn (bao nhiêu|mấy|bao lâu|kém|nhiều)', '\bcosts?\b|\bspend|\bspent\b', 'sổ chi phí|\bledger\b', 'giờ gpu|gpu[- ]?hours?', '\b(vnd|usd)\b|\$', 'ước tính|thực đo', 'bao nhiêu tiền|how much (did|does|will)']
tools_required: [ledger_query]
tools_optional: [round_report, run_card, train_progress, colab_sessions]
checks: [entity_bound_numbers, no_count_verb]
shape: quick
---
Goal: answer what something cost (compute units, GPU hours, money) from the cost ledger, keeping estimated and measured cost apart at every step.

Steps:
1. Call ledger_query for the story, run or kind the question names. For the cost of a round, round_report has the round's cost lines; for one run, run_card.
2. Name the scope first: which run, story or round, and which kind of cost (training, serving, data generation).
3. Write measured and estimated cost on separate lines or in separate columns, each with its word: "thực đo" and "ước tính". A measured line that refers back to an estimate may be set next to it ("ước tính …, thực đo …"), never merged.
4. Totals: add only rows of the same kind. Never one total that mixes measured and estimated; if the question asks for one, give the two sums and say why they stay apart.
5. Units as the rows give them (CU, GPU hours, USD, VND). Convert only when the rows give the rate.
6. A row marked neither measured nor estimated is said as such ("chưa ghi thực đo hay ước tính"); never guess which.
7. Experiments grouped under one "other" row stay one row; never split it or name what is inside.

Sub-questions the answer must cover:
- Cost of what, over which scope?
- How much is measured, how much is estimated, and in which unit?
- What does the ledger not have yet?

Traps already met:
- An estimate was reported as a cost already paid. The ledger keeps the two as separate rows; so does the answer.
- Measured and estimated CU were summed into one figure.
- A cost was filled in for a job the ledger has no row for. Say it is not in the ledger.

Never conclude:
- a measured cost from an estimate, or the reverse.
- that something is cheap or expensive without a reference the rows give.
- a cost per success or per point of result: the ledger and the test are separate records, and dividing one by the other is not in the rows.
