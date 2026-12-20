---
video_url: "https://youtu.be/TnQgeR1i8bo"
prev_url: 01-batch-jobs.md
next_url: 03-optimizing-cost.md
---
# 3.2 Spot GPUs and Surviving Interruptions

If a worker stops after saving Emma’s illustration, what should happen to her order? In this lesson you interrupt one worker, inspect the bucket and send the unfinished orders to a second worker. You're done when you can account for all 25 pictures, show which IDs the second Job actually drew, and calculate the GPU savings for the two attempts.

**Live time and cost.** The [interrupt-and-resume notebook](code/nb-spot-resume.ipynb) starts two paid Spot H100 Jobs in sequence, each with a one-hour timeout. The first worker stays on the GPU while paused. Run the cancel cell promptly. TODO(author): supply the measured wall time and estimated cost of the 3.2 live run.

Use the [module setup](README.md#run-from-your-own-nebius-account) for 3.2. Keep the same run name, project and bucket through cancellation and recovery. After a kernel restart, rerun setup on this computer to resume the unfinished run.

```mermaid
flowchart TD
    first["First Spot Job receives all 25 orders"] --> saved["Worker saves 5 PNGs in Object Storage and pauses"]
    saved --> cancel["Notebook cancels the Job and waits for it to stop"]
    cancel --> inspect["Notebook checks the saved PNGs and lists the 20 missing orders"]
    inspect --> replacement["Replacement Spot Job draws only those 20"]
    replacement --> verify["Check the replacement Job’s drawing timings and the original 5 fingerprints"]
```

## Why a Spot worker can disappear

A preemptible VM lets you use spare GPU capacity at the region’s Spot price. Compute can reclaim it, even while it is starting up. The worker loses its in-memory model and any unfinished drawing. A complete PNG already in Object Storage survives. With `--preemptible --follows-spot-price` the Job accepts the current Spot price without setting a maximum. [Nebius Job settings](https://docs.nebius.com/serverless/jobs/manage)

Both Jobs use `--restart-policy never` so a container failure ends that attempt and you decide what to submit next. The alternative, `--restart-policy on-failure`, lets the platform restart a container that exits with an error. Restarting the entry point gives the worker its input again. Your code still needs a way to recognize completed outputs. [Job restart policies](https://docs.nebius.com/serverless/jobs/manage)

## Cancel after a complete picture reaches the bucket

The notebook **simulates an interruption** with `nebius ai job cancel`. A real preemption can happen at any record. The demonstration worker receives all 25 children and pauses after the fifth saved picture so you can inspect Emma’s image. The cancel cell issues this command and waits for a terminal state:

```bash
nebius ai job cancel "$JOB_ID" --async
```

The notebook reads each PNG from `first/cards/<id>/illustration.png`, verifies that the file is complete and decodes it. For each valid PNG it saves the ID, SHA-256 fingerprint and storage timestamp in `before-resume.json`. An incomplete upload stays eligible for recovery.

## Give the second Job only the missing children

```python
remaining = [kid for kid in kids if kid["id"] not in before]
```

The second Job receives only these rows and writes to `resume/`. The notebook reads the IDs actually drawn from `resume/metrics_batch.json`, intersects them with the saved IDs and rechecks the fingerprints and timestamps under `first/`.

The **“0 regenerated” check passes by construction** in this demonstration. The controller removes the completed children before submission, and the second worker uses a separate output folder. The timing and fingerprint checks verify that the worker followed that plan. Giving this same worker the full CSV would draw Emma again.

## How much did Spot save?

Add the two Job lifetimes from creation to finish, including both startups and the pause, then convert seconds to GPU-hours. Apply both hourly quotes to that same amount of work:

```python
gpu_hours = (first_seconds + resume_seconds) / 3600
saved_usd = gpu_hours * (on_demand_rate - spot_rate)
```

This estimates the price difference for equal GPU time. An uninterrupted regular Job could finish in a different time. The example excludes storage. Check the H100 quotes for your region and record their date. The example Spot rates differ across lessons because they were read on different runs. [Spot rates](https://docs.nebius.com/signup-billing/spot-prices) · [Regular rates](https://docs.nebius.com/compute/resources/pricing)

## Capstone extension: give the worker the full list again

Put the resume check inside the worker. Keep one stable output key per run, record and step across attempts. In the illustration worker, let `output` be the mounted run folder and `full_shard` the list returned by Module 1’s `load_kids`. Check the image format, end marker and decoded pixels before treating a file as finished. A file interrupted during upload can have a name and still be incomplete.

```python
from io import BytesIO
from pathlib import Path

from PIL import Image
from batch_inference import draw_illustration, load_image_model


def complete_png(path: Path) -> bool:
    """Return True for a complete, decodable PNG at this output key."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return False
    if not data.endswith(bytes.fromhex("00000000 49454e44 ae426082")):
        return False
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format != "PNG":
                return False
            image.verify()
        with Image.open(BytesIO(data)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError):
        return False
    return True


model = None
for kid in full_shard:
    picture = output / "cards" / kid.id / "illustration.png"
    if complete_png(picture):
        continue
    picture.parent.mkdir(parents=True, exist_ok=True)
    if model is None:
        model = load_image_model()
    draw_illustration(model, kid.prompt).save(picture)
```

Run the replacement worker only after the previous owner of the shard has stopped. If it receives every row again, it skips Emma before loading the model or adding a drawing timing. Give voice and video their own completion checks so a missing clip does not force another illustration.

## Practice: test both sides of the resume check

In the notebook, identify one ID in `before-resume.json` and one in the resume worker’s timings. Verify that their intersection is empty and their union covers your input. For the capstone extension, test the full-list loop with a complete PNG, an incomplete PNG and a missing file in a local folder. Use a stand-in drawing function that records its calls. Only the latter two IDs should appear.

<!-- nav:start -->
[← Previous: 3.1 Batch Generation with Serverless Jobs](01-batch-jobs.md) · [Next: 3.3 Reducing Media Generation Costs →](03-optimizing-cost.md)
<!-- nav:end -->
