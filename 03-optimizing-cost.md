---
video_url: "https://youtu.be/MeqYnG0dGGE"
prev_url: 02-spot-and-interruption.md
next_url: 04-run-limits.md
---
# 3.3 Reducing Media Generation Costs

A print shop has 25 storybook orders at 9:00. The review team wants all 25 drafts by 9:10. Would you put one child, five children or the whole class on each GPU? In the [cost notebook](code/nb-batch-costs.ipynb) you build a comparison that answers two questions in order. Which setups made the draft handoff? Of those, which spent the least per picture the judge accepted? You're done when you can defend a choice with a time, a PASS count and a cost per PASS.

**Time and cost.** The notebook opens on the free bundled example. For a paid comparison, set `LIVE = True` and choose your own `run_name`. A fresh live comparison schedules **31 paid Spot H100 Jobs**, plus at most one recovery Job. The recording used that extra Job. About 59 minutes elapsed from the first submission to the last Job finish, with judging afterward. The estimated GPU and judge cost was **$3.03** ($3.0287). Separate judge-format tests cost $0.0115. The estimates exclude disks, storage and discounts. [Recorded Jobs, timings and token counts](assets/batch-costs/recording.json)

The recorded parallelism was **five**. A new account’s quota is two preemptible VMs per region. Before running live, set the notebook’s `parallel` variable to your available slots or request enough quota to repeat the five-GPU comparison. Changing concurrency changes the deadline result. [How to check quota](01-batch-jobs.md#quotas-set-how-many-jobs-run-at-once)

## What does each Job get?

Each worker starts on a fresh VM, loads Sana and draws one picture per row. All three setups use the same 25 rows and prompts. The notebook changes the size of the list assigned to each worker:

```python
groups = {
    "one": costs.split_kids(kids, 1),
    "five": costs.split_kids(kids, 5),
    "all": [kids],
}
```

In the one-child setup, five Jobs start together. The controller waits for **all five** to finish before it submits the next group. That repeats across five groups, and each of the 25 Jobs pays its own startup and load time. A single slow Job holds back the next group. Viktor’s Job stopped before it saved a usable picture, so the recovery Job adds time and cost as well. This notebook retries **at most one missing picture in the one-child setup only**. The five-child and 25-child setups report missing pictures without automatically retrying them.

| Children per Job | Jobs used | Last Job finished | Pictures accepted | USD per accepted picture |
|---:|---:|---:|---:|---:|
| 1 | 26 with recovery | 44.4 min | 12/25 | $0.2034 |
| 5 | 5 | 7.2 min | 12/25 | $0.0402 |
| 25 | 1 | 7.1 min | 12/25 | $0.0087 |

The deadline clock runs from the first submission to the last Job finish within each setup. Simultaneous Jobs overlap on that clock, but each contributes its full lifetime to GPU spend. The judge reviews the saved pictures separately. Both five children per Job and 25 children per Job met the ten-minute draft deadline.

## Most of the time went into getting ready

Look at the 25-child row. The Job spent **6.6 minutes on startup and model load**, then **about 25 seconds drawing all 25 pictures**. Five warm GPUs shorten each worker’s drawing list, but starting five copies of Sana costs more and scarcely changes the handoff time here.

Module 1’s full card worker illustrates two other costs you could change. Downloading weights on every fresh Job makes the GPU wait for the network. One experiment would be to stage a pinned copy of the weights on persistent storage near the workers, then time the read and load on a fresh Job, including storage cost. Hardware per step matters too. Preparing text can run on a CPU, while the video step needs enough GPU memory for Wan. Separating those steps can free the larger GPU sooner, at the price of another startup and a transfer of intermediate files. This comparison measures batch size only. [Module 1.4, “What this lesson leaves out”](../01-consistent-media-generation-on-serverless-gpus/04-serving-vs-batch.md#what-this-lesson-leaves-out)

## What does a picture you can send cost?

Inspect Emma’s telescope and Sofia’s paint-set order before revealing the verdicts. A live run uses lesson 2.4’s must-show and must-not-show checklist for each order. The judge runs on Gemma 3 27B (`google/gemma-3-27b-it`), which is not one of the three models compared in lesson 2.4. “Check your account” confirms that your key can use it. The bundled replay shows verdicts saved with an earlier version of the checklist. Emma passes and Sofia receives `RETRY`. Both drawings and both reviews go into the numerator. Only PASS pictures go into the denominator:

```python
cost_per_pass = (gpu_usd + judge_usd) / accepted if accepted else None
```

For the five-Job setup, about $0.4830 divided by 12 gives $0.0402 per PASS. One Job for the whole class used about $0.1047, or $0.0087 per PASS. The same 12 children’s pictures passed in each setup. One GPU therefore met the draft deadline at the lowest measured cost per accepted image. Thirteen orders still need another decision before delivery. The judge’s traces for live reviews are written under Module 3’s `code/runs/judge/`. [Recorded breakdown](assets/batch-costs/recording.json) · [Lesson 2.4 image judge](../02-multi-agent-media-workflows/04-judge-loop.md)

## Practice: change the deadline

Leave replay enabled, change `deadline_minutes` from 10 to 6, and rerun the deadline table. Which setup has demonstrated it can satisfy this new handoff? Use the 25-child startup and drawing times to explain which part of the Job you would investigate before renting more GPUs.

<!-- nav:start -->
[← Previous: 3.2 Spot GPUs and Surviving Interruptions](02-spot-and-interruption.md) · [Next: 3.4 Keeping Batch Runs Within Limits →](04-run-limits.md)
<!-- nav:end -->
