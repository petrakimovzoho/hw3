---
video_url: "https://youtu.be/2REWYwhNM9A"
prev_url: ../02-multi-agent-media-workflows/04-judge-loop.md
next_url: 02-spot-and-interruption.md
---
# 3.1 Batch Generation with Serverless Jobs

Emma wants a telescope. Give her order to the Module 1 worker and follow the picture from a local CSV to your bucket. Then give the same worker 25 orders on two GPUs. You're done when you can find Lucas’s picture, identify the Job that made it, and account for every order in the batch.

**Live time and cost.** This notebook submits three paid Spot H100 Jobs. Emma’s Job runs first, then two Jobs can run together. Each has a one-hour timeout. TODO(author): supply the measured wall time and estimated cost of the 3.1 live run.

Start local JupyterLab using the [module setup](README.md#run-from-your-own-nebius-account). Open the [batch Jobs notebook](code/nb-batch-jobs.ipynb) and run **Check your account**. Match the project, bucket region and subnet to the account where you intend to run. The examples use `gpu-h100-sxm` in `eu-north1`.

## One Job: submit, check status, get the output

Run Emma’s cell once. It writes her row to a local file named `emma.csv` and prints the command it submits. Here is the same command with shell variables standing in for the generated run ID, project, region, bucket ID and local CSV path. Read it alongside the cell output. Running it separately would submit another request.

```bash
# Set RUN_NAME to the run ID printed by setup.
prefix="runs/03-batch-media-generation-at-scale/${RUN_NAME}"
nebius ai job create \
  --parent-id "$PROJECT_ID" --name "${RUN_NAME}-emma" \
  --image docker.io/mnrozhkov/santa-worker:v0.1.0 \
  --container-command python \
  --args "/app/batch_inference.py --kids /inputs/kids.csv --n 1 --step text --step illustration --out /data/${prefix}/emma --region ${REGION} --platform gpu-h100-sxm --preset 1gpu-16vcpu-200gb --billing preemptible" \
  --platform gpu-h100-sxm --preset 1gpu-16vcpu-200gb \
  --preemptible --follows-spot-price --disk-size 100Gi --timeout 1h \
  --restart-policy never --inject-file "${EMMA_CSV}:/inputs/kids.csv" \
  --volume "${BUCKET_ID}:/data:rw" --async --format json
```

The helper adds `--subnet-id` when you set `NEBIUS_SUBNET_ID` and validates a new request with `--dry-run` first. The worker reads the injected CSV at `/inputs/kids.csv`. Its text step copies the prepared greeting, wish and prompt into `card.json`. The illustration step loads Sana and draws the prompt. Because `/data` is a writable bucket mount, the illustration survives the Job.

Use the Job ID printed by the cell as `JOB_ID` below. You can also open the Job’s logs under **Serverless AI → Jobs**.

```bash
nebius ai job get "$JOB_ID" --format json
nebius ai job logs "$JOB_ID" --follow
```

Look for `illustration 1/1 k01` in the log. When the Job reaches `COMPLETED`, open `s3://<bucket>/runs/03-batch-media-generation-at-scale/<run-id>/emma/cards/k01/illustration.png`. The notebook displays this same object. If Emma’s Job failed, check its log before starting the other two.

## Quotas set how many Jobs run at once

Each active Job uses a Compute VM, a disk and its capacity, and at least one IP allocation. Count an additional allocation and a public IPv4 address if you request a public address. Regular GPU VMs also consume a GPU quota for their platform. A new account starts with **2 regular VMs and 2 preemptible VMs per region**. A running Endpoint or DevLab can use the same allowances. [Serverless pricing and quotas](https://docs.nebius.com/serverless/pricing-quotas)

In the console, open **Administration → Limits → Quotas**. Select the region for your project and compare current usage with the limit for preemptible VMs, disks, total SSD capacity and allocations. The two-Job overlap demo needs two available slots. For Homework 3, one available Spot GPU is enough: run the groups one after another. If more slots are free, you can overlap groups within your quota. Quota permits a request. Spot capacity still has to be available at launch. [How to view and change quotas](https://docs.nebius.com/overview/quotas)

## Split a small batch across parallel Jobs

A shard is the list of records one worker owns. Split the 25 rows into two disjoint lists. Emma appears again because her first Job was a separate one-record exercise.

```python
groups = {"kids-01-13": kids[:13], "kids-14-25": kids[13:]}
```

Submit both groups before waiting for either one. Each Job gets its own CSV and output folder, loads Sana once and draws its assigned pictures in order. The notebook saves the Job IDs locally so rerunning a submit cell in the same run can reopen that Job. If you close the notebook before it finishes, check the console and cancel any active Job you no longer need.

## Collect results and track completed records

A Job can stop after writing some pictures. To collect results, the notebook visits the expected bucket key for each child and tries to open the PNG. Each row in `summary.json` carries the child ID, Job ID, and either the image URI or a failure reason. The gallery leaves a gap if an image is missing. A missing file and an invalid file both count as failed.

The worker normally writes `metrics_batch.json` beside its `cards/` folder. If both timing files are present, `worker_overlap_s` is the overlap between the two worker intervals. A positive value proves the workers ran together. A missing interval leaves the overlap unknown.

## Practice: trace one order through the batch

Find Lucas in the gallery, open the URI from his summary row, and match his Job ID to the shard that contains him. Check that completed plus failed equals 25. If any orders failed, use their reasons and Job logs to make a list of just the IDs you would send to a recovery Job.

<!-- nav:start -->
[← Previous: 2.4 Review Images Before Making a Video](../02-multi-agent-media-workflows/04-judge-loop.md) · [Next: 3.2 Spot GPUs and Surviving Interruptions →](02-spot-and-interruption.md)
<!-- nav:end -->
