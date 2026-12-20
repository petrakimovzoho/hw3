import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, str(Path(__file__).resolve().parent))

from batch_costs import review_picture
from batch_jobs import SpotBatch, read_rows, wait_for_jobs
from module2 import LLMPrice, check_judge_account, live_judge
from spot_resume import (
    cancel_and_wait,
    drawn_order_ids,
    fingerprints,
    finished_time,
    job_info,
    save_json,
    wait_for_pictures,
)

BUCKET = os.environ["BUCKET"]
RUN_ID = "hw3-factory-run1"
SPOT_RATE = 0.85  # H100 Spot rate ($/hr)
JUDGE_PRICE = LLMPrice(input_per_m=0.10, output_per_m=0.30)

# Лимиты ДЗ 3
BUDGET_USD = 2.00
DEADLINE_MIN = 90.0
MIN_ACCEPTANCE = 0.45  # в 3.3 pass rate был 48%; 45% отсеет брак без ложной остановки


async def main() -> None:
    await check_judge_account()

    orders = read_rows(Path("assets/kids.csv"))[:200]
    assert len(orders) == 200, f"Ожидалось 200 заказов, получено {len(orders)}"

    # Разбиваем на 8 оптимальных батчей по 25 заказов
    groups = {f"grp-{i + 1:02d}": orders[i * 25 : (i + 1) * 25] for i in range(8)}

    batch = SpotBatch(BUCKET, run_id=RUN_ID)
    batch.show_account()

    all_jobs: dict[str, str] = {}
    peak_parallel = 1

    # --- 1. Группа 1: прерывание после 5 готовых картинок ---
    g1_label = "grp-01"
    g1_job = batch.submit(g1_label, groups[g1_label])
    all_jobs[g1_label] = g1_job

    print(f"[{g1_label}] Ждём 5 готовых PNG перед прерыванием...")
    wait_for_pictures(batch, g1_job, g1_label, count_needed=5)
    cancel_and_wait(g1_job, g1_label)

    before_fp = fingerprints(batch, g1_label)
    save_json(batch, "before-resume.json", before_fp)
    completed_before = sorted(before_fp.keys())
    print(f"[{g1_label}] Сохранено до прерывания ({len(completed_before)}): {completed_before}")

    # --- 2. Возобновление только для оставшихся заказов группы 1 ---
    remaining_g1 = [o for o in groups[g1_label] if o["id"] not in before_fp]
    g1_resume_label = "grp-01-resume"
    g1_resume_job = batch.submit(g1_resume_label, remaining_g1)
    all_jobs[g1_resume_label] = g1_resume_job
    wait_for_jobs({g1_resume_label: g1_resume_job})

    drawn_on_resume_set = drawn_order_ids(batch, g1_resume_label)
    after_fp = fingerprints(batch, g1_label)
    assert before_fp == after_fp, "SHA-256 файлов до прерывания изменились!"
    regenerated = sorted(drawn_on_resume_set.intersection(before_fp.keys()))
    print(f"[{g1_resume_label}] Перерисовано: {len(regenerated)}")

    # --- 3. Остальные 7 групп по 25 заказов ---
    for label in list(groups.keys())[1:]:
        jid = batch.submit(label, groups[label])
        all_jobs[label] = jid
        wait_for_jobs({label: jid})

    # --- 4. Ревью всех 200 иллюстраций судьёй ---
    print("Запускаем проверку 200 иллюстраций судьёй...")
    judge = live_judge()

    order_source: dict[str, tuple[str, str]] = {}
    for oid in completed_before:
        order_source[oid] = (g1_label, g1_job)
    for o in remaining_g1:
        order_source[o["id"]] = (g1_resume_label, g1_resume_job)
    for label in list(groups.keys())[1:]:
        jid = all_jobs[label]
        for o in groups[label]:
            order_source[o["id"]] = (label, jid)

    reviews = []
    for i, order in enumerate(orders, 1):
        label, jid = order_source[order["id"]]
        rev = await review_picture(batch, label, jid, order, judge, brief=None)
        reviews.append(rev)
        if i % 25 == 0:
            print(f"Проверено {i}/200...")

    completed_records = sum(1 for r in reviews if r.get("image_sha256"))
    reviewed_illustrations = sum(
        1 for r in reviews if r.get("verdict") not in {None, "MISSING", "INVALID"}
    )
    accepted_illustrations = sum(1 for r in reviews if r.get("verdict") == "PASS")

    # --- 5. Подсчёт времени и стоимости по всем 9 Job ---
    total_gpu_s = 0.0
    created_times = []
    finished_times = []

    for label, jid in all_jobs.items():
        info = job_info(jid)
        c_time = datetime.fromisoformat(info["metadata"]["created_at"])
        fb = "before-resume.json" if label == g1_label else None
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
        "job_ids": list(all_jobs.values()),
        "peak_parallel_jobs": peak_parallel,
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
