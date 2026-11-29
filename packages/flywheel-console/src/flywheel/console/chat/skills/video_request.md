---
id: video_request
focus: [rollout, rollouts]
triggers: ['\bvideos?\b(?!\s+(egocentric|ego|người|của người|human))', '(xem|mở|phát|cho xem|show|play|watch|open).{0,25}(video|clip|cảnh quay)', 'video.{0,40}cho thấy', 'cho (tôi |mình )?xem (lại )?video|link (video|xem)|video links?', 'footage|recording', 'what does (it|the video|the rollout) show']
tools_required: [rollouts]
tools_optional: [rollout_get, conditions]
checks: [no_video_claim, entity_bound_numbers]
shape: quick
---
Goal: answer a request to see a rollout's video, or what a video shows, by giving the links of the right rollouts and what the scorer measured. The assistant does not watch videos and never describes one.

Steps:
1. Find the rollouts the question means: by id with rollout_get (e.g. "M/l2-s1000107-r1"), or with rollouts filtered by run, level, seed, outcome or failure ("lượt hỏng", "lượt đặt lệch", "lượt tệ nhất").
2. Say once, near the start: "Trợ lý không tự xem video; dưới đây là link để bạn xem và các số bộ chấm đo được."
3. For each rollout (at most five): run, level, seed, repeat, outcome, then its two links copied exactly as the row gives them, "[trái](<video_left>) · [phải](<video_right>)", then what the scorer measured: distance (cm), yaw (độ), the failure label in words, the failed step, simulated time.
4. When no row carries a link, say "video của lượt này chưa có trên console", and still give the follow link and the scorer's numbers.
5. "Video cho thấy gì?": answer with the scorer's numbers for that rollout, framed as "bộ chấm đo được …", never as what the video shows.

Sub-questions the answer must cover:
- Which rollouts, named exactly?
- Where are their video links, or are there none in the console?
- What did the scorer measure for each?

Traps already met:
- "Video cho thấy khay nghiêng" was written from a scorer label while no video existed in the index. The assistant reads numbers, not pictures.
- Links were rebuilt by hand and broke. Copy them exactly from the rows.
- A question about the team's egocentric video was taken for a rollout video. Egocentric clips are another topic (the egocentric pipeline), not this skill.

Never conclude:
- anything a video shows: no "video cho thấy", "trong video", "the video shows", "as seen in the video".
- a cause of the failure from the video; at most the scorer's label and numbers.
- a link to a rollout of a run whose result is not presented: the lookups never give one, and the answer never invents one.
