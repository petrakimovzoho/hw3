"""Launch the course worker and read its pictures from Object Storage."""

import csv
import io
import json
import os
import re
import shlex
import subprocess
import time
from datetime import datetime
from math import ceil
from pathlib import Path
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from PIL import Image, ImageDraw
from pydantic import BaseModel

TERMINAL = {"COMPLETED", "CANCELLED", "CANCELED", "FAILED", "ERROR", "DELETING"}

WORKER_IMAGE = "docker.io/mnrozhkov/santa-worker:v0.1.0"
PLATFORM = "gpu-h100-sxm"
PRESET = "1gpu-16vcpu-200gb"
DISK_SIZE = "100Gi"
JOB_TIMEOUT = "1h"
JOB_WAIT_SECONDS = 75 * 60
PNG_END = bytes.fromhex("00000000 49454e44 ae426082")
IMAGE_SIZE = (512, 512)

type Order = dict[str, str]


class PictureResult(BaseModel):
    """The outcome of one child's illustration."""

    id: str
    name: str
    job_id: str
    status: Literal["completed", "failed"]
    image: str | None
    reason: str | None = None


class BatchSummary(BaseModel):
    """Job states and per-order results for lesson 3.1."""

    run_id: str
    jobs: dict[str, str]
    job_states: dict[str, str]
    worker_windows: dict[str, dict[str, str]]
    worker_overlap_s: float | None
    completed: int
    failed: int
    records: list[PictureResult]


def cli(*args: str) -> str:
    """Run a Nebius CLI command and return its output."""
    result = subprocess.run(["nebius", *args], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def read_rows(path: Path) -> list[Order]:
    """Read the CSV in its original order."""
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def write_shard(path: Path, rows: list[Order]) -> None:
    """Write the orders assigned to one Job."""
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class SpotBatch:
    """Submit the course worker and read its outputs from one run folder."""

    def __init__(self, bucket: str, worker: str = WORKER_IMAGE, *, run_id: str) -> None:
        """Read the CLI project, verify bucket access over S3 and create the local run folder."""
        self.profile = cli("profile", "current")
        self.project = cli("config", "get", "parent-id")
        self.subnet = os.getenv("NEBIUS_SUBNET_ID")
        # fmt: off
        info = json.loads(cli(
            "storage", "bucket", "get-by-name",
            "--name", bucket,
            "--parent-id", self.project,
            "--format", "json",
        ))
        # fmt: on
        self.region = info["status"]["region"]
        self.bucket_id = info["metadata"]["id"]
        self.bucket = bucket
        self.worker = worker
        self.storage_session = boto3.Session()
        self.s3 = self.storage_session.client(
            "s3",
            region_name=self.region,
            endpoint_url=f"https://storage.{self.region}.nebius.cloud",
        )
        self.s3.head_bucket(Bucket=bucket)

        # Reopening a notebook should reuse its Job receipts.
        home = Path(__file__).parent / "runs" / self.project / bucket
        home.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,35}[a-z0-9]", self.run_id):
            raise ValueError("Use 2–37 lowercase letters, digits or hyphens for the run name.")
        self.folder = home / self.run_id
        self.folder.mkdir(exist_ok=True)
        self.prefix = f"runs/03-batch-media-generation-at-scale/{self.run_id}"

    def check_summary(self, lesson: str) -> None:
        """Reject a run name whose saved summary belongs to another lesson."""
        identifiers = {
            "3.1": {"records", "worker_windows"},
            "3.2": {"drawn_on_resume", "regenerated_count"},
            "3.3": {"runs", "judge_usd_per_million"},
            "3.4": {"limits", "stop_reason"},
        }
        raw = read_object(self.s3, self.bucket, f"{self.prefix}/summary.json")
        if raw is not None:
            report = json.loads(raw)
            if not isinstance(report, dict) or not identifiers[lesson].issubset(report):
                raise ValueError(
                    f"This summary is not from lesson {lesson}. Please use a new run name."
                )

    def show_account(self) -> None:
        """Show the routing information used by this kernel. No Job is submitted."""
        print("Nebius CLI profile:", self.profile)
        print("Jobs project:", self.project)
        print("Bucket access verified:", self.bucket, f"({self.region})")
        print("Storage profile:", self.storage_session.profile_name)
        print("Storage credential source:", self.storage_session.get_credentials().method)
        print("Subnet:", self.subnet or "project default")

    def submit(
        self,
        label: str,
        children: list[Order],
        *,
        worker_command: str | None = None,
        extra_files: tuple[tuple[Path, str], ...] = (),
    ) -> str:
        """Submit a CSV to the Module 1 worker or the supplied lesson script."""
        shard = self.folder / f"{label}.csv"
        if shard.exists() and read_rows(shard) != children:
            raise ValueError(
                f"{label} already has a different list of children. Use a new run name."
            )
        write_shard(shard, children)
        worker_args = worker_command or (
            f"/app/batch_inference.py --kids /inputs/kids.csv --n {len(children)} "
            f"--step text --step illustration --out /data/{self.prefix}/{label} "
            f"--region {self.region} --platform {PLATFORM} --preset {PRESET} --billing preemptible"
        )
        # fmt: off
        request = [
            "ai", "job", "create",
            "--parent-id", self.project,
            "--name", f"{self.run_id}-{label}",
            "--image", self.worker,
            "--container-command", "python",
            "--args", worker_args,
            "--platform", PLATFORM,
            "--preset", PRESET,
            "--preemptible",
            "--follows-spot-price",
            "--disk-size", DISK_SIZE,
            "--timeout", JOB_TIMEOUT,
            "--restart-policy", "never",
            "--inject-file", f"{shard}:/inputs/kids.csv",
            "--volume", f"{self.bucket_id}:/data:rw",
        ]
        # fmt: on
        for local, remote in extra_files:
            request.extend(["--inject-file", f"{local}:{remote}"])
        if self.subnet:
            request.extend(["--subnet-id", self.subnet])
        receipt = self.folder / f"{label}-job.json"
        if not receipt.exists():
            cli(*request, "--dry-run")
        return submit_once(request, receipt)

    def image(self, label: str, child_id: str) -> Image.Image:
        """Load one child’s finished illustration from the bucket."""
        key = f"{self.prefix}/{label}/cards/{child_id}/illustration.png"
        image = read_image(self.s3, self.bucket, key)
        if image is None:
            raise FileNotFoundError(f"s3://{self.bucket}/{key}")
        return image

    def results(
        self, groups: dict[str, list[Order]], jobs: dict[str, str], states: dict[str, str]
    ) -> tuple[dict[str, Any], dict[str, Image.Image]]:
        """Save the batch summary locally and in the bucket and return its pictures."""
        summary, images = collect_batch(self.s3, self.bucket, self.prefix, groups, jobs, states)
        report = json.dumps(summary, indent=2)
        (self.folder / "summary.json").write_text(report)
        self.s3.put_object(
            Bucket=self.bucket,
            Key=f"{self.prefix}/summary.json",
            Body=report.encode(),
            ContentType="application/json",
        )
        return summary, images


def submit_once(request: list[str], receipt: Path) -> str:
    """A second execution of a cell reuses its Job, including after a kernel restart."""
    name = request[request.index("--name") + 1]
    try:
        with receipt.open("x") as stream:
            stream.write(json.dumps({"name": name}))
    except FileExistsError:
        saved = json.loads(receipt.read_text())
        if "job_id" in saved:
            return saved["job_id"]
        # A prior submission might have reached Nebius before its ID was saved.
        # If lookup fails, leave the receipt in place for manual reconciliation.
        project = request[request.index("--parent-id") + 1]
        # fmt: off
        job = json.loads(cli(
            "ai", "job", "get-by-name",
            "--name", name,
            "--parent-id", project,
            "--format", "json",
        ))
        # fmt: on
        job_id = job["metadata"]["id"]
    else:
        command = [*request, "--async", "--format", "json"]
        print(shlex.join(["nebius", *command]), flush=True)
        operation = json.loads(cli(*command))
        job_id = operation["resource_id"]
    temporary = receipt.with_suffix(".tmp")
    temporary.write_text(json.dumps({"name": name, "job_id": job_id}))
    temporary.replace(receipt)
    return job_id


def wait_for_jobs(jobs: dict[str, str], interval: int = 15) -> dict[str, str]:
    """Poll until each Job reaches a terminal state."""
    states = {}
    deadline = time.monotonic() + JOB_WAIT_SECONDS
    while time.monotonic() < deadline:
        for label, job_id in jobs.items():
            if states.get(label) in TERMINAL:
                continue
            job = json.loads(cli("ai", "job", "get", job_id, "--format", "json"))
            state = job["status"]["state"]
            if states.get(label) != state:
                print(f"{label}  {job_id}  {state}", flush=True)
            states[label] = state
        if all(state in TERMINAL for state in states.values()):
            return states
        time.sleep(interval)
    raise TimeoutError(f"Check these Jobs in the console before submitting again: {jobs}")


def read_object(s3: Any, bucket: str, key: str) -> bytes | None:
    """Read a bucket object, returning None for a missing key."""
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"NoSuchKey", "404", "NotFound"}:
            return None
        raise
    with response["Body"] as stream:
        return stream.read()


def read_image(s3: Any, bucket: str, key: str) -> Image.Image | None:
    """Decode a stored PNG as an RGB picture."""
    data = read_object(s3, bucket, key)
    if data is None:
        return None
    with Image.open(io.BytesIO(data)) as image:
        if image.format != "PNG":
            raise ValueError(f"Expected a PNG at {key}")
        return image.convert("RGB")


def collect_batch(
    s3: Any,
    bucket: str,
    prefix: str,
    groups: dict[str, list[Order]],
    jobs: dict[str, str],
    states: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Image.Image]]:
    """Check each PNG, including outputs from workers that stopped partway through."""
    images = {}
    records = []
    windows = {}
    for label, group in groups.items():
        for row in group:
            child_id = row["id"]
            key = f"{prefix}/{label}/cards/{child_id}/illustration.png"
            record = {"id": child_id, "name": row["name"], "job_id": jobs[label]}
            try:
                image = read_image(s3, bucket, key)
            except (ValueError, OSError) as exc:
                record.update(status="failed", image=None, reason=f"invalid PNG: {exc}")
            else:
                if image is None:
                    record.update(status="failed", image=None, reason="missing PNG")
                else:
                    images[child_id] = image
                    record.update(status="completed", image=f"s3://{bucket}/{key}")
            records.append(record)
        raw = read_object(s3, bucket, f"{prefix}/{label}/metrics_batch.json")
        if raw is not None:
            timing = json.loads(raw)
            windows[label] = {k: timing[k] for k in ("started_at", "finished_at")}

    overlap = None
    if len(windows) == 2:
        start = max(datetime.fromisoformat(w["started_at"]) for w in windows.values())
        end = min(datetime.fromisoformat(w["finished_at"]) for w in windows.values())
        overlap = round(max(0.0, (end - start).total_seconds()), 3)
    summary = BatchSummary(
        run_id=prefix.rsplit("/", 1)[-1],
        jobs=jobs,
        job_states=states,
        worker_windows=windows,
        worker_overlap_s=overlap,
        completed=len(images),
        failed=len(records) - len(images),
        records=records,
    )
    return summary.model_dump(exclude_unset=True), images


def contact_sheet(records: list[dict[str, Any]], images: dict[str, Image.Image]) -> Image.Image:
    """Lay out the available pictures with one labelled space per order."""
    columns = 5
    tile_width, tile_height = 146, 136
    cell_width, cell_height = tile_width + 8, tile_height + 25
    rows = ceil(len(records) / columns)
    sheet = Image.new("RGB", (columns * cell_width, rows * cell_height), "white")
    draw = ImageDraw.Draw(sheet)
    for i, row in enumerate(records):
        x, y = (i % columns) * cell_width, (i // columns) * cell_height
        if row["id"] in images:
            tile = images[row["id"]].copy()
            tile.thumbnail((tile_width, tile_height))
            sheet.paste(tile, (x, y))
        draw.text((x + 2, y + tile_height + 3), f"{row['id']}  {row['name']}", fill="black")
    return sheet
