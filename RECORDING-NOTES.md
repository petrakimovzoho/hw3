# Module 3 recording notes

## Switching accounts

Start a new terminal for the filming account. Replace the example project ID with the one in that account’s console. Create the named CLI profile once, then activate it whenever you switch back. Enter storage credentials off camera.

```bash
nebius profile create --profile filming --parent-id "PASTE_YOUR_PROJECT_ID"
nebius profile activate filming
nebius profile current
nebius config get parent-id
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN NEBIUS_SUBNET_ID
aws configure --profile filming
export AWS_PROFILE=filming
```

Compare the printed project ID with the console, and replace the Module 2 judge key locally. Use a different run name for each account. After a kernel restart, live setup resumes the unfinished run with the same lesson and name on this computer. After completion, live setup starts a new run.

## 3.1 Batch Jobs

### Before you launch Emma’s first Job

1. Open the [3.1 notebook](code/nb-batch-jobs.ipynb) beside **Serverless AI → Jobs** in the Nebius console. Have the course bucket open in another tab.
2. Keep `LIVE = True` and run **Check your account**. Match **Jobs project** to the console project ID and **Bucket access verified** to the bucket name and region. Check **Nebius CLI profile** and **Storage profile** if you use more than one account. For a new run, point out the ID next to **New run**. At this point no Job has been submitted. For the parallel exercise later in 3.1, [check quota for two Spot GPUs](01-batch-jobs.md#quotas-set-how-many-jobs-run-at-once).
3. Under **Run Emma’s Job**, run just the cell that prints **Emma wants a telescope**. The picture it displays is the saved Module 1 illustration.
4. **Pause with the next cell visible:** `emma_job = batch.submit("emma", [emma])`. Running this cell starts the first paid Job of a new run. It requests one Spot H100, reads Emma’s prepared prompt, draws with Sana, and writes the new PNG to the bucket. The cell prints the Job ID so you can follow it in the console.

Display the command, follow Emma’s logs, then open Lucas’s picture from the summary. Keep account identifiers and credentials off screen.

## 3.2 Interrupt and resume

For the recording, show `Saved 5/25: Mika (k05)` in the Job log. The worker pauses there. Run the notebook’s cancel cell and watch the Job move from `CANCELLING` to `CANCELLED`. A Spot eviction can happen earlier or later. Both Jobs use `--restart-policy never` so you control what gets submitted next.

The final cell compares the two Jobs’ combined elapsed time at example Spot and on-demand GPU rates. The estimate includes startup and the filming pause. Use current H100 rates for your recording. [Spot prices](https://docs.nebius.com/signup-billing/spot-prices) · [On-demand prices](https://docs.nebius.com/compute/resources/pricing)

## 3.3 Recording walkthrough

3.3 and 3.4 open on the free bundled example. For a paid run, set `LIVE = True` and choose your own run name. Use `LIVE = False` with the same run name for retakes. The figures and verdicts in the example script below belong to the published run. Read the corresponding values from your own tables on camera.

| On screen | What to say |
|---|---|
| **1. Open the order queue.** Show the ten-minute deadline, then Emma’s and Sofia’s orders. | “It’s nine o’clock. Emma ordered a telescope and Sofia ordered a paint set. We have 23 more orders behind them. At ten past nine, the reviewer needs 25 pictures on the desk. How many GPUs would you book?” |
| **2. Split the same list three ways.** Run the cell that prints 25 × 1, 5 × 5 and 1 × 25. Pause before revealing the timings. | “One Job means one GPU loads our Module 1 model. We can give it Emma alone, Emma and four classmates, or the whole class. Each child still gets their own picture. With five GPUs available, which plan do you think will make the handoff?” |
| **3. Reveal the handoff table.** Point to the one-child row, then the two rows near seven minutes. | “One child per Job took 44 minutes. Spot stopped Viktor’s worker, so we used the recovery from 3.2 and counted the extra Job. Five Jobs of five took 7.2 minutes. One Job drawing all 25 took 7.1. Both had all the drafts ready by ten past.” |
| **4. Show the pictures before running the verdict cell.** Let viewers look for each gift. | “I can see Emma’s telescope. Can you find Sofia’s paint set? There’s a tree on an open book. Let’s see what our Module 2 judge says. Emma passes. Sofia needs another attempt. We paid to draw and review both.” |
| **5. Read the cost table and make the call.** Point to accepted pictures, dollars per accepted picture, then startup and drawing time. | “The same 12 pictures passed in every setup. Five Jobs cost about 48 cents altogether. Divide that by 12 and we paid four cents per keeper. One Job cost about ten cents altogether, or less than a cent per keeper. It spent six and a half minutes getting ready and just 25 seconds drawing. For this queue, I’d book one GPU.” |
| **6. Close on the remaining orders.** Show the final cell. | “We made the draft handoff. We have 12 pictures we can send and 13 orders that still need work. I’d look at what the judge flagged before spending money on another run.” |

## 3.4 Recording walkthrough

| Show | Say |
|---|---|
| The limits and the 25 names | “We have 25 cents, ten minutes, and a 70% quality floor. All 25 names go into one Job. After the first five pictures, we need four passes to keep drawing.” |
| Sofia’s failed-record test | “An empty wishlist is a bad order. We catch it before renting a GPU. I broke a copy so Sofia’s original paint-set order still goes to the worker.” |
| The live cell and the Jobs console | “Here’s our one Job ID. It loads the same drawing model as Module 1 and saves the pictures in our bucket. After five, the model stays on the GPU while our notebook sends the pictures to the judge.” |
| The five verdicts and the worker’s decision | “Count the passes. If we miss 70%, the worker exits before picture six. If we meet the floor, the same worker draws the next five.” |
| The final summary and the bucket | “Check how many PNGs reached storage. Read the stop reason and elapsed time, then add the GPU estimate and the judge’s token cost. The GPU clock includes the time we waited for the verdicts.” |

Show the Job ID, verdicts, unstarted orders and cost from your own summary. Switch to `LIVE = False` with the same run name for a retake.
