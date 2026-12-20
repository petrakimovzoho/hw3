<p align="center">
  <img src="../images/module-3-cover.png" alt="Module 3, Make it scale: Batch Media Generation at Scale. Run, recover, optimize, control: batch Jobs, Spot GPUs with resume, cost per usable output and run limits. You ship Homework 3: Factory Scale Challenge" width="100%">
</p>

# Module 3: Batch Media Generation at Scale

In Module 1 you ran a worker over a list. In Module 2 you reviewed its pictures. Now split 25 orders across Spot GPUs, recover after an interruption, measure what each accepted picture costs, and decide when the worker should stop.

The lessons build on the CLI and bucket from [1.4](../01-consistent-media-generation-on-serverless-gpus/04-serving-vs-batch.md), the cost formulas from [1.5](../01-consistent-media-generation-on-serverless-gpus/05-measuring-costs.md), the GPU Job tools from [2.3](../02-multi-agent-media-workflows/03-gpu-tools.md), and the image judge from [2.4](../02-multi-agent-media-workflows/04-judge-loop.md).

> [!IMPORTANT]
> Homework 3 works with one available Spot GPU. Run batches one at a time, or overlap them within your existing quota. [How to check quota](01-batch-jobs.md#quotas-set-how-many-jobs-run-at-once)

> [!WARNING]
> If you stop a notebook early, cancel any active Jobs with `nebius ai job cancel <job_ID>` and stop any Endpoints you started. Each lesson Job has a timeout. Lesson 3.4 adds a spending limit before submission and checks it again during the run.

<p align="center">
  <img src="../images/diagram-batch-scale.png" alt="Records fan out to Spot GPU workers that save progress after each record. An interrupted worker returns its records to the queue. Each result is written once to object storage, with a cost report. An interrupted run resumes and skips records that are already done" width="100%">
</p>

## Run from your own Nebius account

Run JupyterLab on your laptop as in Module 2. Your local Nebius CLI selects the project that runs the GPU Jobs. Your storage credentials let the notebook read the pictures in that project’s bucket. Lessons 3.3 and 3.4 also use Token Factory to judge the pictures.

**Already completed Modules 1 and 2 on this account?** Reuse the CLI profile and bucket from lesson 1.4 and the judge key from Module 2. [Start JupyterLab and check your account](#start-jupyterlab-and-check-your-account). If you only used the DevLab or browsed the bucket in the console, complete the laptop storage setup below. Module 3 reads the PNGs from Python.

### First time on this account

1. **Connect your project and bucket.** Follow the [Module 1 CLI and bucket setup](../01-consistent-media-generation-on-serverless-gpus/04-serving-vs-batch.md#set-up-the-cli-and-the-bucket). Use the default Nebius CLI profile and check that `nebius config get parent-id` matches your project in the console. Configure the default AWS profile with `aws configure`, using your Nebius Object Storage access key, secret and bucket region. The notebook needs read/write access to the bucket, and the Job needs to mount it read/write. If the project has multiple subnets, set `NEBIUS_SUBNET_ID` to the one you want.
2. **Connect the judge for paid runs of 3.3 and 3.4.** Follow the [Module 2 key setup](../02-multi-agent-media-workflows/02-agent.md) and put `NEBIUS_API_KEY` in your local `02-multi-agent-media-workflows/code/.env`. The judge reads this file before the kernel environment. **Check your account** prints the model your key can access and where the key came from. The bundled examples run without credentials.

### Start JupyterLab and check your account

From the repository root, in the terminal with your course profile selected, run:

```bash
export BUCKET="your-course-bucket"
uv sync --extra notebooks
uv run jupyter lab
```

In the [3.1 notebook](code/nb-batch-jobs.ipynb), run **Check your account** first. Nothing is submitted until you run Emma’s submit cell.

### Replay your own run

Lessons 3.1 and 3.2 open in live mode. Lessons 3.3 and 3.4 open on the free bundled example. For a paid run, set `LIVE = True` and choose your own `run_name`. After a kernel restart, use the same lesson, name, project and bucket on this computer to resume the unfinished run. Rerunning a submit cell reuses its Job receipt. To abandon a run, cancel its active Jobs before choosing a different name.

Once the notebook saves its final summary for replay, the next live setup starts a new run. To replay your latest completed run, set `LIVE = False` and use the same name. Keep the local `code/runs/` folder. Choose a different name to keep another completed run available. If set, `COURSE_RUN_ID` overrides the notebook name. Leave it unset to use the notebook’s `run_name`, including `"course-example"`.

## What you will learn

By the end of this module, you will be able to:

* Submit a GPU Job, check its status and retrieve its output, then split a batch across parallel Jobs and track which records completed
* Run batch work on Spot GPUs, save progress after each completed record, and resume an interrupted run without regenerating finished assets
* Measure startup and generation costs, compare one record per Job with several records sharing one model load, and pick the configuration with the lowest cost per usable output at your quality bar
* Set a spending limit, timeouts and a minimum acceptance rate, check that the run stops when a limit is breached, and report completion, failures, quality and cost

The lesson workers use Sana on a Spot H100 (`gpu-h100-sxm`). They run the text and illustration steps on the first 25 rows of the [prepared Module 1 dataset](../01-consistent-media-generation-on-serverless-gpus/assets/kids.csv). Each live notebook writes its own `summary.json` under `runs/03-batch-media-generation-at-scale/<run-id>/` in the bucket and in its local run folder. The standard Module 1 worker writes per-step timings to `metrics_batch.json` when it finishes. The custom 3.4 worker reports progress through checkpoint files. The judge writes live traces under Module 3’s `code/runs/judge/`.

## Live run costs

Lessons 3.1 and 3.2 open in live mode. Lessons 3.3 and 3.4 open on the free bundled replay. The following live estimates cover GPU time and, where applicable, review tokens. Check current rates for your region before starting a fresh run. [Spot prices](https://docs.nebius.com/signup-billing/spot-prices) · [Compute prices](https://docs.nebius.com/compute/resources/pricing)

| Lesson | Live work | Estimated cost |
|---|---|---|
| 3.1 | Emma’s Job followed by two parallel Jobs | TODO(author): supply the measured wall time and estimated cost of the 3.1 live run. |
| 3.2 | One interrupted Job and one recovery Job | TODO(author): supply the measured wall time and estimated cost of the 3.2 live run. |
| 3.3 | 31 planned Jobs plus one recovery in the recording | About $3.03. [Recorded comparison](assets/batch-costs/recording.json) |
| 3.4 | One Job supervised at five-picture checkpoints | About $0.10. [Recorded run](assets/run-limits/recording.json) |

## Lessons

* [3.1 Batch Generation with Serverless Jobs](01-batch-jobs.md) · [Video](https://youtu.be/2REWYwhNM9A)
* [3.2 Spot GPUs and Surviving Interruptions](02-spot-and-interruption.md) · [Video](https://youtu.be/TnQgeR1i8bo)
* [3.3 Reducing Media Generation Costs](03-optimizing-cost.md) · [Video](https://youtu.be/MeqYnG0dGGE)
* [3.4 Keeping Batch Runs Within Limits](04-run-limits.md) · [Video](https://youtu.be/ggbnwOyjosQ)

## Homework 3: Factory Scale Challenge

### From the lessons to the homework

Use the same worker steps as lesson 3.1, `--step text --step illustration`, to draw one picture for each of the [200 homework orders](../examples/mediafactory/data/kids.csv). Prepare each order’s `wish`, `greeting` and `prompt` as text. Split the rows into groups that fit your Spot quota. One available GPU can run them in sequence.

Interrupt one Job after it saves a few pictures. Give its replacement only the missing orders and use the worker’s output to show which IDs it drew. Voice and video are optional extensions after the illustration run.

Choose and justify your own minimum acceptance rate. In 3.3, the judge passed only 12 of 25 pictures. Copying the 70% floor stops the recorded 3.4 run after five. Submit one homework `summary.json` covering all attempts, including elapsed time, total cost, review counts and proof of resume. The [homework instructions and summary template](../cohorts/2026/homework/03-batch-media-generation-at-scale/homework.md#summaryjson-template) define the fields and how to compute them.

## Capstone Step

Run your own records through your capstone pipeline on 100 records (10 for video) with one interruption → resume. Keep `summary.json`: it is your capstone cost report. See [projects](../projects).

# Community Notes

Did you take notes? You can share them here:

* Add your notes here!
