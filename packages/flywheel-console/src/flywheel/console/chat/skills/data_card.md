---
id: data_card
focus: [dataset]
triggers: ['(bộ|tập) dữ liệu', '\bdatasets?\b', 'thẻ dữ liệu|data card', 'thành phần', '(gồm|có) (những )?(gì|bao nhiêu episode)', 'bao nhiêu episode', 'nguồn gốc|lineage|đến từ đâu', 'tập train', '\b(bộ|tập) [\w-]*\d[\w-]*', 'train (trên|bằng|với) (dữ liệu|tập|bộ)|dữ liệu (nào|gì)', '(được )?(tạo|sinh|lấy) từ đâu', 'train set', 'what.{0,20}in (the )?(dataset|train set)', '#/data/']
tools_required: [catalog_search]
tools_optional: [dataset_stats, qa_summary, lineage, run_card, episode_list]
checks: [entity_bound_numbers, no_internal_names, no_count_verb]
shape: quick
---
Goal: describe ONE dataset: what it holds, its QA, where it comes from, and which runs train on it, keeping the parts a run really used apart from the batch they came from.

Steps:
1. Find the dataset with catalog_search (by id, alias or text). If two match, name both and ask which one; never guess.
2. Card: kind of data ("egocentric", "teleop", "synthetic"), task, episodes, hours, frames, size, from dataset_stats.
3. QA: pass, flag and reject counts and the main reasons, from qa_summary. QA status comes from the rule layer; the assistant never changes it.
4. Origin: the parents and what is built from it, from lineage, in one or two lines.
5. Which runs use it: from run_card, the parts each run really used ("phần thực dùng"), by kind and story, next to the batch each came from ("lô gốc"). When the two differ, say both numbers and that the run trained on the first.

Sub-questions the answer must cover:
- What kind of data, how much, for which task?
- What did QA keep, flag and reject, and why?
- Where does it come from?
- Which runs train on it, and how much of it did each really use?

Traps already met:
- The batch size was given as what a run trained on. The run used only part of the batch; the run card says which part.
- Two datasets with close names were mixed. Use the id exactly as the catalog gives it.

Never conclude:
- that a dataset helped or hurt a result: that is a question for data_to_result and needs a control run.
- quality from size alone ("nhiều episode nên tốt").
- anything about a dataset the presented data does not list: say that the data presented has no such dataset.
