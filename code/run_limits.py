"""Supervise one Spot Job and decide after each group whether it can continue."""

import asyncio
import json
import math
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError
from pydantic_ai import Agent

from batch_costs import (
    VISION_MODEL,
    PictureReview,
    check_judge_account,
    live_judge,
    review_picture,
    write_json,
)
from batch_jobs import TERMINAL, Order, SpotBatch, read_object
from limits_models import (
    DEFAULT_CHECKPOINT_SIZE,
    Limits,
    LimitsSummary,
    RunConfig,
)
from module2 import TRACES, LLMPrice, receipts
from spot_resume import cancel_and_wait, finished_time, job_info, save_json

LABEL = "orders"
REVIEW_RESERVE = 0.001  # USD per picture reserved for the admission check, not a token price.


def validate_order(order: Order) -> None:
    """Require a wishlist so the judge has something to look for."""
    if not order["wishlist"].strip():
        raise ValueError(f"{order['id']} ({order['name']}): missing wishlist")


def check_inputs(
    orders: list[Order], checkpoint_size: int, limits: Limits, price: LLMPrice
) -> None:
    """Check every order and limit before reserving a run name or submitting a Job."""
    for order in orders:
        validate_order(order)
    if not orders:
        raise ValueError("Supply at least one order.")
    if len({order["id"] for order in orders}) != len(orders):
        raise ValueError("Each order must have a unique ID.")
    if checkpoint_size < 1:
        raise ValueError("Use at least one picture per checkpoint.")
    if not all(
        math.isfinite(v) and v > 0
        for v in (limits.budget_usd, limits.timeout_minutes, limits.spot_rate)
    ):
        raise ValueError("Budget, timeout and hourly quote must be positive.")
    if not 0 <= limits.min_acceptance <= 1:
        raise ValueError("Set the acceptance floor between zero and one.")
    if not all(math.isfinite(v) and v >= 0 for v in (price.input_per_m, price.output_per_m)):
        raise ValueError("Judge token prices must be finite and nonnegative.")


def stored(batch: SpotBatch, filename: str) -> bytes | None:
    """Read an object under this run's bucket prefix."""
    return read_object(batch.s3, batch.bucket, f"{batch.prefix}/{filename}")


def matching_config(
    data: bytes, orders: list[Order], limits: Limits, size: int, price: LLMPrice
) -> RunConfig:
    """Check that saved checkpoint signals belong to this workload and its prices."""
    config = RunConfig.model_validate_json(data)
    if (
        config.orders != orders
        or config.limits != limits
        or config.checkpoint_size != size
        or config.judge_usd_per_million != price
    ):
        raise ValueError("Different orders, checkpoint size or limits. Please use a new run name.")
    return config


def finished_run(
    batch: SpotBatch, orders: list[Order], limits: Limits, size: int, price: LLMPrice
) -> dict[str, Any] | None:
    """Reuse a matching summary after checking the original orders in its manifest."""
    data = stored(batch, "summary.json")
    if data is None:
        return None
    report = json.loads(data)
    if not isinstance(report, dict) or not {"limits", "stop_reason", "queued"} <= report.keys():
        raise ValueError("This summary belongs to another lesson. Please use a new run name.")
    if (
        report["limits"] != limits.model_dump()
        or report["queued"] != len(orders)
        or report["judge_usd_per_million"] != price.model_dump()
    ):
        raise ValueError("Different limits, prices or queue size. Please use a new run name.")
    manifest = stored(batch, "manifest.json")
    if manifest is None:
        raise ValueError("The saved run is missing its manifest. Please use a new run name.")
    matching_config(manifest, orders, limits, size, price)
    print("Reusing the finished run", batch.run_id)
    if report.get("error"):
        print(report["error"])
    return report


def check_budget(order_count: int, limits: Limits) -> None:
    """Reserve enough budget for the entire time limit and a review for every picture."""
    allowance = limits.timeout_minutes / 60 * limits.spot_rate + order_count * REVIEW_RESERVE
    if allowance > limits.budget_usd:
        raise ValueError(f"Job not submitted: estimated allowance ${allowance:.4f} exceeds budget.")


def reserve_run(
    batch: SpotBatch, orders: list[Order], limits: Limits, size: int, price: LLMPrice
) -> RunConfig:
    """Reuse a local deadline or reserve a fresh manifest before starting a worker."""
    path = batch.folder / "limits.json"
    if path.exists():
        config = matching_config(path.read_bytes(), orders, limits, size, price)
    else:
        config = RunConfig(
            limits=limits,
            orders=orders,
            checkpoint_size=size,
            judge_usd_per_million=price,
            worker_deadline=time.time() + limits.timeout_minutes * 60,
        )
        # Only one notebook can claim the bucket prefix and its ready/decision files.
        try:
            batch.s3.put_object(
                Bucket=batch.bucket,
                Key=f"{batch.prefix}/manifest.json",
                Body=config.model_dump_json().encode(),
                IfNoneMatch="*",
            )
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] == 412:
                raise ValueError(
                    "Run already started. Resume in the original folder or use a new run name."
                ) from error
            raise
    write_json(path, config.model_dump())
    return config


def judge_spend(job_id: str, price: LLMPrice) -> float:
    """Price every recorded judge reply, including retries and partial checkpoints."""
    events = [event for path in (TRACES / job_id).glob("*/*.jsonl") for event in receipts(path)]
    return price.cost(sum(e["tokens_in"] for e in events), sum(e["tokens_out"] for e in events))


def estimated_spend(start: datetime, job_id: str, limits: Limits, price: LLMPrice) -> float:
    """Combine the elapsed GPU estimate with tokens already used."""
    elapsed = (datetime.now(UTC) - start).total_seconds()
    return elapsed / 3600 * limits.spot_rate + judge_spend(job_id, price)


def decide(config: RunConfig, spent: float, reviews: list[dict[str, Any]], last_group: bool) -> str:
    """Compare elapsed time, estimated spend and cumulative acceptance with their limits."""
    if time.time() >= config.worker_deadline:
        return "job_timeout"
    if spent >= config.limits.budget_usd:
        return "budget_limit"
    accepted = sum(r["verdict"] == "PASS" for r in reviews)
    if accepted / len(reviews) < config.limits.min_acceptance:
        return "acceptance_rate_below_minimum"
    return "queue_completed" if last_group else "continue"


async def review_checkpoint(
    batch: SpotBatch,
    job_id: str,
    group: list[Order],
    judge: Agent,
    reviews: list[dict[str, Any]],
    floor: float,
) -> None:
    """Review one ready group concurrently and persist its verdicts in queue order."""
    async with asyncio.TaskGroup() as tasks:
        pending = [
            tasks.create_task(review_picture(batch, LABEL, job_id, order, judge)) for order in group
        ]
    results = [task.result() for task in pending]
    reviews.extend(results)
    write_json(batch.folder / "reviews.json", reviews)
    for picture in results:
        print(f"  {picture['name']}: {picture['verdict']}", flush=True)
    accepted = sum(r["verdict"] == "PASS" for r in reviews)
    print(f"{accepted}/{len(reviews)} accepted · floor {floor:.0%}", flush=True)


async def monitor_job(
    batch: SpotBatch, job_id: str, config: RunConfig, price: LLMPrice, judge: Agent
) -> None:
    """Read ready markers, check budget and quality, then release each checkpoint."""
    start = datetime.fromisoformat(job_info(job_id)["metadata"]["created_at"])
    previous_state = None
    reviews: list[dict[str, Any]] = []
    orders, limits = config.orders, config.limits
    first = 0
    decision = "continue"
    while True:
        state = job_info(job_id)["status"]["state"]
        if state != previous_state:
            print(state, flush=True)
            previous_state = state
        if state in TERMINAL:
            return
        checkpoint = min(first + config.checkpoint_size, len(orders))
        if decision != "continue" or not stored(batch, f"{LABEL}/ready-{checkpoint}"):
            await asyncio.sleep(2)
            continue

        group = orders[first:checkpoint]
        spend = estimated_spend(start, job_id, limits, price)
        if spend + len(group) * REVIEW_RESERVE > limits.budget_usd:
            decision = "budget_limit"
        else:
            await review_checkpoint(batch, job_id, group, judge, reviews, limits.min_acceptance)
            spend = estimated_spend(start, job_id, limits, price)
            decision = decide(config, spend, reviews, checkpoint == len(orders))
        if decision != "continue":
            write_json(batch.folder / "stop.json", decision)
        batch.s3.put_object(
            Bucket=batch.bucket,
            Key=f"{batch.prefix}/{LABEL}/decision-{checkpoint}",
            Body=decision.encode(),
        )
        first = checkpoint


def saved_reviews(batch: SpotBatch, job_id: str, orders: list[Order]) -> list[PictureReview]:
    """Recover completed judge calls even when a timeout cut a checkpoint short."""
    reviews = []
    for order in orders:
        folder = batch.folder / "reviews" / LABEL / order["id"]
        for path in folder.glob("*.json"):
            review = PictureReview.model_validate_json(path.read_bytes())
            if review.job_id == job_id:
                reviews.append(review)
                break
    return reviews


def saved_cards(batch: SpotBatch) -> set[str]:
    """List the card and illustration files that the worker actually saved."""
    prefix = f"{batch.prefix}/{LABEL}/cards/"
    pages = batch.s3.get_paginator("list_objects_v2").paginate(Bucket=batch.bucket, Prefix=prefix)
    return {item["Key"][len(prefix) :] for page in pages for item in page.get("Contents", [])}


def build_summary(
    batch: SpotBatch,
    job_id: str,
    config: RunConfig,
    price: LLMPrice,
    reason: str | None,
    error: str | None,
) -> LimitsSummary:
    """Count the durable outputs and estimate costs over the observed Job lifetime."""
    job = job_info(job_id)
    state = job["status"]["state"]
    start = datetime.fromisoformat(job["metadata"]["created_at"])
    try:
        end = finished_time(batch, LABEL, job)
        time_basis = "Job creation to terminal timestamp"
    except ValueError:
        end = datetime.now(UTC)
        time_basis = "Job creation to observed terminal state (upper estimate)"
    seconds = (end - start).total_seconds()
    stop_file = batch.folder / "stop.json"
    if reason in (None, "job_timeout") and stop_file.exists():
        reason = json.loads(stop_file.read_text())
    if not reason:
        reason = "job_timeout" if time.time() >= config.worker_deadline else state.lower()

    files = saved_cards(batch)
    ids = [o["id"] for o in config.orders]
    generated = [child for child in ids if f"{child}/illustration.png" in files]
    unstarted = [
        child for child in ids if f"{child}/card.json" not in files and child not in generated
    ]
    reviews = saved_reviews(batch, job_id, config.orders)
    accepted = sum(r.verdict == "PASS" for r in reviews)
    gpu = seconds / 3600 * config.limits.spot_rate
    judge = judge_spend(job_id, price)
    report = LimitsSummary(
        run_id=batch.run_id,
        job_id=job_id,
        job_state=state,
        stop_reason=reason,
        limits=config.limits,
        queued=len(ids),
        order_ids=ids,
        generated=len(generated),
        generated_ids=generated,
        generation_failures=len(ids) - len(unstarted) - len(generated),
        reviewed=len(reviews),
        awaiting_review=len(set(generated) - {r.id for r in reviews}),
        accepted=accepted,
        not_accepted=len(reviews) - accepted,
        acceptance_rate=accepted / len(reviews) if reviews else None,
        reviews=reviews,
        unstarted=len(unstarted),
        unstarted_ids=unstarted,
        created=start.isoformat(),
        ended=end.isoformat(),
        elapsed_seconds=seconds,
        time_basis=time_basis,
        judge_model=VISION_MODEL,
        judge_usd_per_million=price,
        estimated_gpu_usd=gpu,
        estimated_judge_usd=judge,
        estimated_cost_usd=gpu + judge,
    )
    if error:
        report.error = error
    return report


async def run_with_limits(
    batch: SpotBatch,
    orders: list[Order],
    budget_usd: float,
    timeout_minutes: float,
    min_acceptance: float,
    spot_rate: float,
    price: LLMPrice,
    *,
    checkpoint_size: int = DEFAULT_CHECKPOINT_SIZE,
) -> dict[str, Any]:
    """Run one Spot worker under budget, wall-clock and acceptance limits."""
    limits = Limits(
        budget_usd=budget_usd,
        timeout_minutes=timeout_minutes,
        min_acceptance=min_acceptance,
        spot_rate=spot_rate,
    )
    check_inputs(orders, checkpoint_size, limits, price)
    report = finished_run(batch, orders, limits, checkpoint_size, price)
    if report is not None:
        return report
    check_budget(len(orders), limits)
    await check_judge_account()
    judge = live_judge()
    config = reserve_run(batch, orders, limits, checkpoint_size, price)
    job_id = batch.submit(
        LABEL,
        orders,
        worker_command=f"/app/limited_worker.py /inputs/kids.csv /data/{batch.prefix}/{LABEL}",
        extra_files=(
            (Path(__file__).with_name("limited_worker.py"), "/app/limited_worker.py"),
            (batch.folder / "limits.json", "/inputs/limits.json"),
        ),
    )
    print(f"One Spot Job · {job_id} · {len(orders)} orders", flush=True)

    reason = error = None
    timer = asyncio.timeout(config.worker_deadline - time.time())
    try:
        async with timer:
            await monitor_job(batch, job_id, config, price, judge)
    except Exception as exc:
        if isinstance(exc, TimeoutError) and timer.expired():
            reason = "job_timeout"
        else:
            reason = "controller_error"
            error = traceback.format_exc()
            traceback.print_exc()
        cancel_and_wait(job_id, LABEL)
    except BaseException:
        cancel_and_wait(job_id, LABEL)
        raise

    summary = build_summary(batch, job_id, config, price, reason, error)
    report = summary.model_dump(mode="json", exclude_unset=True)
    save_json(batch, "summary.json", report)
    return report
