"""Storage and Job helpers for the interruption demo."""

import hashlib
import io
import json
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image
from pydantic import BaseModel

from batch_jobs import PNG_END, TERMINAL, Order, SpotBatch, cli, read_object, wait_for_jobs

PICTURE_WAIT_SECONDS = 65 * 60
type Fingerprints = dict[str, dict[str, str]]


class ResumeCost(BaseModel):
    """Estimates at the two hourly rates for the same elapsed GPU time."""

    basis: str
    gpu_hours_estimate: float
    spot_usd_per_hour: float
    on_demand_usd_per_hour: float
    spot_usd_estimate: float
    on_demand_usd_estimate: float
    saved_usd_estimate: float


class ResumeSummary(BaseModel):
    """Record the provenance of the original and resumed pictures."""

    run_id: str
    jobs: dict[str, str]
    job_states: dict[str, str]
    completed_before_interruption: list[str]
    drawn_on_resume: list[str]
    regenerated_ids: list[str]
    regenerated_count: int
    completed: int
    cost: ResumeCost


def submit_pausing_worker(
    batch: SpotBatch, label: str, children: list[Order], pause_after: int
) -> str:
    """Submit a worker that waits for cancellation after the requested picture."""
    if not 0 < pause_after < len(children):
        raise ValueError("Pause after at least one picture and before the batch finishes.")
    # Rerunning a cell can reuse a worker already paused at its original count.
    checkpoint = batch.folder / f"{label}-pause.txt"
    try:
        with checkpoint.open("x") as stream:
            stream.write(str(pause_after))
    except FileExistsError:
        if checkpoint.read_text() != str(pause_after):
            raise ValueError(
                "This Job has a different pause point. Check or cancel the existing Job, then use a new run name."
            ) from None
    command = f"/app/pause_worker.py /inputs/kids.csv /data/{batch.prefix}/{label} {pause_after} {len(children)}"
    script = Path(__file__).with_name("pause_worker.py")
    return batch.submit(
        label, children, worker_command=command, extra_files=((script, "/app/pause_worker.py"),)
    )


def job_info(job_id: str) -> dict[str, Any]:
    """Fetch a Job’s current metadata and state."""
    return json.loads(cli("ai", "job", "get", job_id, "--format", "json"))


def picture_keys(batch: SpotBatch, attempt: str) -> Iterator[str]:
    """Yield the illustration keys already visible for one attempt."""
    prefix = f"{batch.prefix}/{attempt}/cards/"
    pages = batch.s3.get_paginator("list_objects_v2").paginate(Bucket=batch.bucket, Prefix=prefix)
    for page in pages:
        for item in page.get("Contents", []):
            key = item["Key"]
            if key.endswith("/illustration.png"):
                yield key


def wait_for_pictures(batch: SpotBatch, job_id: str, label: str, count_needed: int) -> None:
    """Wait for a checkpoint or an earlier Spot interruption."""
    previous = None
    deadline = time.monotonic() + PICTURE_WAIT_SECONDS
    while time.monotonic() < deadline:
        count = sum(1 for _ in picture_keys(batch, label))
        state = job_info(job_id)["status"]["state"]
        if (state, count) != previous:
            print(f"{state} · {count} pictures in the bucket", flush=True)
            previous = (state, count)
        if state in TERMINAL:
            if fingerprints(batch, label):
                return  # A real Spot interruption may arrive before the checkpoint.
            raise RuntimeError(
                f"{job_id} stopped before saving a picture. Use a new run name for the demo."
            )
        if count >= count_needed:
            return
        time.sleep(5)
    raise TimeoutError(f"Check {job_id} in the Jobs console.")


def cancel_and_wait(job_id: str, label: str) -> str:
    """Cancel a running Job and wait for the terminal state."""
    state = job_info(job_id)["status"]["state"]
    if state not in TERMINAL and state not in {"CANCELLING", "CANCELING"}:
        print(f"nebius ai job cancel {job_id} --async", flush=True)
        try:
            cli("ai", "job", "cancel", job_id, "--async")
        except RuntimeError:
            if job_info(job_id)["status"]["state"] not in TERMINAL:
                raise
    return wait_for_jobs({label: job_id}, interval=3)[label]


def fingerprints(batch: SpotBatch, attempt: str) -> Fingerprints:
    """Fingerprint complete PNGs so resumed work can be checked independently."""
    pictures = {}
    for key in picture_keys(batch, attempt):
        obj = batch.s3.get_object(Bucket=batch.bucket, Key=key)
        with obj["Body"] as stream:
            data = stream.read()
        try:
            with Image.open(io.BytesIO(data)) as picture:
                if picture.format != "PNG":
                    raise ValueError("expected a PNG")
                picture.verify()
            # Pillow can decode all pixels even if the upload lost its final checksum.
            if not data.endswith(PNG_END):
                raise ValueError("missing complete PNG end marker")
            with Image.open(io.BytesIO(data)) as picture:
                picture.load()
        except (OSError, ValueError, SyntaxError) as error:
            print(f"Skipping incomplete picture {key}: {error}")
            continue
        child_id = key.split("/")[-2]
        pictures[child_id] = {
            "key": key,
            "sha256": hashlib.sha256(data).hexdigest(),
            "last_modified": obj["LastModified"].isoformat(),
        }
    return pictures


def save_json(batch: SpotBatch, filename: str, value: dict[str, Any]) -> None:
    """Save a JSON report in the bucket and the matching local folder."""
    data = json.dumps(value, indent=2, sort_keys=True)
    batch.s3.put_object(
        Bucket=batch.bucket,
        Key=f"{batch.prefix}/{filename}",
        Body=data.encode(),
        ContentType="application/json",
    )
    (batch.folder / filename).write_text(data)


def first_snapshot(batch: SpotBatch, label: str = "first") -> Fingerprints:
    """Reuse the original fingerprint snapshot across notebook restarts."""
    saved = read_object(batch.s3, batch.bucket, f"{batch.prefix}/before-resume.json")
    if saved is not None:
        return json.loads(saved)
    before = fingerprints(batch, label)
    if not before:
        raise RuntimeError("No complete PNGs found to resume from.")
    save_json(batch, "before-resume.json", before)
    return before


def drawn_order_ids(batch: SpotBatch, label: str) -> set[str]:
    """Read the IDs that the worker actually drew from its illustration timings."""
    data = read_object(batch.s3, batch.bucket, f"{batch.prefix}/{label}/metrics_batch.json")
    if data is None:
        raise RuntimeError(f"The {label} Job has no final metrics. Check its status and logs.")
    return set(json.loads(data)["steps"]["illustration"]["latency_s"])


def finished_time(
    batch: SpotBatch, label: str, job: dict[str, Any], *, fallback_key: str | None = None
) -> datetime:
    """Read the Job end time or use a supplied post-stop object as an upper estimate."""
    status = job["status"]
    if status.get("finished_at"):
        return datetime.fromisoformat(status["finished_at"])
    if status["state"] in {"CANCELLED", "CANCELED"}:
        # fmt: off
        ops = json.loads(cli(
            "ai", "job", "operation", "list",
            "--resource-id", job["metadata"]["id"],
            "--format", "json",
        ))
        # fmt: on
        for op in ops.get("operations", []):
            if op["description"].lower() == "cancel job" and op.get("finished_at"):
                return datetime.fromisoformat(op["finished_at"])
    # Some Spot failures have no end time. The saved snapshot was taken just after the stop.
    if fallback_key is not None:
        obj = batch.s3.head_object(Bucket=batch.bucket, Key=f"{batch.prefix}/{fallback_key}")
        return obj["LastModified"]
    raise ValueError(f"No finish time is available for Job {label}.")


def save_summary(
    batch: SpotBatch,
    jobs: dict[str, str],
    before: Fingerprints,
    drawn: set[str],
    spot_rate: float,
    regular_rate: float,
    *,
    interrupted_label: str = "first",
) -> dict[str, Any]:
    """Save the evidence for this run alongside the pictures."""
    seconds = 0.0
    states = {}
    for label, job_id in jobs.items():
        job = job_info(job_id)
        states[label] = job["status"]["state"]
        created = datetime.fromisoformat(job["metadata"]["created_at"])
        fallback = "before-resume.json" if label == interrupted_label else None
        finished = finished_time(batch, label, job, fallback_key=fallback)
        seconds += (finished - created).total_seconds()
    hours = seconds / 3600
    cost = ResumeCost(
        basis="one GPU per Job, create-to-finish elapsed time, fixed example rates",
        gpu_hours_estimate=round(hours, 4),
        spot_usd_per_hour=spot_rate,
        on_demand_usd_per_hour=regular_rate,
        spot_usd_estimate=round(hours * spot_rate, 4),
        on_demand_usd_estimate=round(hours * regular_rate, 4),
        saved_usd_estimate=round(hours * (regular_rate - spot_rate), 4),
    )
    redrawn = drawn.intersection(before)
    report = ResumeSummary(
        run_id=batch.run_id,
        jobs=jobs,
        job_states=states,
        completed_before_interruption=sorted(before),
        drawn_on_resume=sorted(drawn),
        regenerated_ids=sorted(redrawn),
        regenerated_count=len(redrawn),
        completed=len(drawn.union(before)),
        cost=cost,
    ).model_dump()
    save_json(batch, "summary.json", report)
    return report
