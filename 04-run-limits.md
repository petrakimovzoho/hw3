---
video_url: "https://youtu.be/ggbnwOyjosQ"
prev_url: 03-optimizing-cost.md
next_url: ../04-evaluation-observability-production/01-evaluating-media-quality.md
---
# 3.4 Keeping Batch Runs Within Limits

One GPU can draw all 25 orders. Should it draw picture six if only three of the first five pass review? In the [run-limits notebook](code/nb-run-limits.ipynb), you give one worker all 25 rows and use decisions from the notebook to control how far it gets. You're done when you can explain why a Job marked `COMPLETED` left 20 orders untouched and reconcile the saved pictures, verdicts and spend.

**Time and cost.** The notebook opens on the free bundled example. For a paid Job, set `LIVE = True` and choose your own `run_name`. The recorded live Job used one Spot H100 for **6 min 53 s** and cost an estimated **$0.0984** for GPU time and judge tokens. Disk, storage and discounts are outside that estimate. Use the [module setup](README.md#run-from-your-own-nebius-account) before submitting a fresh paid Job. Keep the notebook connected while it supervises the worker. [Recorded summary](assets/run-limits/recording.json)

## Choose the limits before submitting

```python
budget_usd = 0.25
timeout_minutes = 10
min_acceptance = 0.70
```

- **Budget.** Before submission, the notebook estimates GPU cost for the full time allowance plus a review allowance for every order. If that exceeds the budget, it raises an error before renting a GPU. At each checkpoint it checks elapsed GPU time and judge spend, including whether there is room to review the next group. Because these are estimates and the Job takes time to shut down, the guard is an application spending limit.
- **Time.** The ten-minute deadline starts **before the GPU is provisioned**. Startup, model loading, drawing, and waiting for reviews all use the same allowance. A slow start can exhaust it and end in `job_timeout` with zero pictures. The controller cancels the outstanding Job at the deadline. The worker also enforces the deadline locally once started. The native one-hour Job timeout is a fallback if the notebook disconnects during provisioning.
- **Minimum acceptance rate.** After each group, divide cumulative PASS verdicts by all reviews so far. A value below the floor stops further drawing. At 70%, at least four of the first five have to pass to continue.

Try the validation cell before launching anything. It blanks the wishlist on a copy of Sofia’s order and reports a validation failure. Her real row still has the paint set. Input validation catches bad rows before submission, so this demonstration does not add a generation failure to the report.

## How a warm worker waits for the notebook

```mermaid
flowchart TD
    start["One Spot Job receives all 25 orders"] --> draw["Same worker draws 5 pictures, saves them and waits"]
    draw --> budget{"Budget available for review?"}
    budget -->|No| stop["Stop drawing and report the reason"]
    budget -->|Yes| judge["Judge reviews the 5 saved pictures"]
    judge --> limits{"Under budget and meeting the acceptance floor?"}
    limits -->|No| stop
    limits -->|Yes| more{"Orders left?"}
    more -->|Yes| draw
    more -->|No| done["Finish and save the summary"]
    start -.-> deadline["Deadline applies throughout the Job"]
    deadline -->|Time runs out| stop
```

The worker saves `card.json` and `illustration.png` for each child. After five pictures it writes `orders/ready-5` into the run folder in Object Storage. It keeps Sana loaded and waits. The notebook sees the marker, checks its budget and time, and reviews that group of five PNGs. It writes the result to `orders/decision-5`. With the decision `continue`, the same Job draws the next group and writes `ready-10`. Any stop decision tells the worker to exit. The number in each filename is the cumulative count, so a worker waiting for picture ten cannot consume the earlier decision for picture five.

Follow the recorded first checkpoint. Emma, Lucas and Mika earned `PASS`. Noah and Sofia earned `RETRY`. Three of five is 60%, below the shipped 70% floor. The notebook sent `acceptance_rate_below_minimum`, and the worker exited normally before starting picture six. That is why Nebius reports `COMPLETED`. Five PNGs reached storage, three passed, two need another attempt and 20 orders were never started. The GPU remained allocated while the judge reviewed. Its estimated $0.09746 plus $0.00093 for the judge gives $0.09839 before rounding. [Saved verdicts and cost](assets/run-limits/recording.json)

## Read the stop reason

| `stop_reason` in the summary | What happened |
|---|---|
| `queue_completed` | The final group was reviewed and all limits allowed it to finish. |
| `acceptance_rate_below_minimum` | Cumulative PASS fraction fell below the configured floor. |
| `budget_limit` | The estimated spend left too little room for the pending reviews, or reached the budget after review. A refusal before submission raises an error without creating a Job. |
| `job_timeout` | The shared deadline expired during startup, drawing or review. |
| `controller_error` | The notebook encountered an unexpected error while supervising the Job. Inspect the traceback and check the Job’s terminal state. |
| Lowercase platform state, such as `failed` or `cancelled` | The Job reached a terminal state before the notebook recorded a checkpoint stop reason. Inspect that Job’s logs. |

The live notebook saves `summary.json` in the run’s bucket prefix and its local run folder. Compare `generated`, `reviewed` and `unstarted` before interpreting the acceptance rate. An unstarted order has neither a draft nor a verdict.

## Practice: let the first group through

Using the saved numbers, set `min_acceptance = 0.5` and evaluate `3 / 5 < min_acceptance`. Would this checkpoint stop on quality? Replay always displays the original run. To watch the worker continue, set `LIVE = True`, choose your own `run_name`, use the lower floor and rerun setup and the account check before submitting. If the first five again produce three PASS verdicts and there is time and budget left, look for `decision-5` containing `continue` and then `ready-10` under the same Job ID. Compare the new stop reason with the replay.

<!-- nav:start -->
[← Previous: 3.3 Reducing Media Generation Costs](03-optimizing-cost.md) · [Next: 4.1 Evaluating Media Quality →](../04-evaluation-observability-production/01-evaluating-media-quality.md)
<!-- nav:end -->
