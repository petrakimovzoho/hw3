import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai import Agent, PromptedOutput

load_dotenv()
sys.path.insert(0, str(Path(__file__).resolve().parent))

import module2
from batch_costs import review_picture
from batch_jobs import SpotBatch, read_rows
from module2 import INSTRUCTIONS, LLMPrice, Review, check_judge_account, judge_model
from spot_resume import (
    drawn_order_ids,
    fingerprints,
    finished_time,
    job_info,
    save_json,
)

BUCKET = os.environ["BUCKET"]
RUN_ID = "hw3-factory-run1"
SPOT_RATE = 0.85
JUDGE_PRICE = LLMPrice(input_per_m=0.10, output_per_m=0.30)
MIN_ACCEPTANCE = 0.45

# Точные ID всех 9 выполненных Job из лога
ALL_JOBS = {
    "grp-01": "aijob-e00e3qmmqg0wa2zeaz",
    "grp-01-resume": "aijob-e00pqqn47bm5tdqhy3",
    "grp-02": "aijob-e00yf49vvsbvpq0vfv",
    "grp-03": "aijob-e00kqck2ts19gk01wc",
    "grp-04": "aijob-e00ah6c43yp0ndsh77",
    "grp-05": "aijob-e00znj5h5x2xdztntj",
    "grp-06": "aijob-e00c8afbvfy3mtaa65",
    "grp-07": "aijob-e00t9y8bmjjj0z6a4q",
    "grp-08": "aijob-e00kc69jzf00xdjw7w",
}


def fixed_live_judge() -> Agent:
    """Создаёт судью с одним user-сообщением без дублирования ролей для Gemma 3."""
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": "review", "schema": Review.model_json_schema()},
    }
    return Agent(
        judge_model(),
        output_type=PromptedOutput(
            Review,
            template=f"{INSTRUCTIONS}\n\nRespond with JSON matching this schema:\n{{schema}}",
        ),
        model_settings={"temperature": 0, "extra_body": {"response_format": response_format}},
    )


async def main() -> None:
    await check_judge_account()

    orders = read_rows(Path("assets/kids.csv"))[:200]
    groups = {f"grp-{i + 1:02d}": orders[i * 25 : (i + 1) * 25] for i in range(8)}

    batch = SpotBatch(BUCKET, run_id=RUN_ID)
    batch.show_account()

    # Восстанавливаем данные о прерывании и возобновлении группы 1
    before_fp = fingerprints(batch, "grp-01")
    completed_before = sorted(before_fp.keys())
    remaining_g1 = [o for o in groups["grp-01"] if o["id"] not in before_fp]
    drawn_on_resume_set = drawn_order_ids(batch, "grp-01-resume")
    regenerated = sorted(drawn_on_resume_set.intersection(before_fp.keys()))

    print(f"До прерывания сохранено: {len(completed_before)}, перерисовано: {len(regenerated)}")

    order_source: dict[str, tuple[str, str]] = {}
    for oid in completed_before:
        order_source[oid] = ("grp-01", ALL_JOBS["grp-01"])
    for o in remaining_g1:
        order_source[o["id"]] = ("grp-01-resume", ALL_JOBS["grp-01-resume"])
    for label in list(groups.keys())[1:]:
        jid = ALL_JOBS[label]
        for o in groups[label]:
            order_source[o["id"]] = (label, jid)

    judge = fixed_live_judge()
    print("Запускаем проверку 200 иллюстраций судьёй...")

    reviews = []
    for i, order in enumerate(orders, 1):
        label, jid = order_source[order["id"]]
        rev = await review_picture(batch, label, jid, order, judge, brief=None)
        reviews.append(rev)
        if i % 25 == 0:
            passed = sum(1 for r in reviews if r.get("verdict") == "PASS")
            print(f"Проверено {i}/200 (PASS пока: {passed})...")

    completed_records = sum(1 for r in reviews if r.get("image_sha256"))
    reviewed_illustrations = sum(
        1 for r in reviews if r.get("verdict") not in {None, "MISSING", "INVALID"}
    )
    accepted_illustrations = sum(1 for r in reviews if r.get("verdict") == "PASS")

    total_gpu_s = 0.0
    created_times = []
    finished_times = []

    for label, jid in ALL_JOBS.items():
        info = job_info(jid)
        c_time = datetime.fromisoformat(info["metadata"]["created_at"])
        fb = "before-resume.json" if label == "grp-01" else None
        f_time = finished_time(batch, label, info, fallback_key=fb)
        created_times.append(c_time)
        finished_times.append(f_time)
        total_gpu_s += (f_time - c_time).total_seconds()

    end_clock = max(max(finished_times), datetime.now(UTC))
    actual_wall_min = round((end_clock - min(created_times)).total_seconds() / 60, 2)

    gpu_cost = (total_gpu_s / 3600) * SPOT_RATE
    tokens_in = sum(r.get("tokens_in", 0) for r in reviews)
    tokens_out = sum(r.get("tokens_out", 0) for r in reviews)
    judge_cost = JUDGE_PRICE.cost(tokens_in, tokens_out)
    total_cost_usd = round(gpu_cost + judge_cost, 4)

    pass_rate = accepted_illustrations / reviewed_illustrations if reviewed_illustrations else 0.0
    outcome = (
        "completed"
        if pass_rate >= MIN_ACCEPTANCE and completed_records == 200
        else f"acceptance_rate_{pass_rate:.2%}"
    )

    summary = {
        "records": 200,
        "completed_records": completed_records,
        "outcome": outcome,
        "job_ids": list(ALL_JOBS.values()),
        "peak_parallel_jobs": 1,
        "actual_wall_min": actual_wall_min,
        "total_cost_usd": total_cost_usd,
        "accepted_illustrations": accepted_illustrations,
        "reviewed_illustrations": reviewed_illustrations,
        "completed_before_interruption": completed_before,
        "generated_on_resume": sorted(drawn_on_resume_set),
        "regenerated_count": len(regenerated),
    }

    save_json(batch, "summary.json", summary)
    Path("summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\n=== ИТОГОВЫЙ SUMMARY.JSON ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
