"""Track unfinished and completed lesson runs on this computer."""

import re
from pathlib import Path
from uuid import uuid4

RUNS = Path(__file__).resolve().parent / "runs"


def check_name(name: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,35}[a-z0-9]", name):
        raise ValueError("Use 2–37 lowercase letters, digits or hyphens for the run name.")


def live_id(lesson: str, name: str) -> str:
    """Reuse the local ID until the notebook publishes its completed run."""
    check_name(name)
    if name == "course-example":
        raise ValueError("Choose your own run_name for a live run.")
    pointer = RUNS / "in-progress" / lesson / name
    pointer.parent.mkdir(parents=True, exist_ok=True)
    if not pointer.exists():
        run_id = f"{name[:24]}-{uuid4().hex[:12]}"
        temp = pointer.with_name(f".{run_id}.tmp")
        temp.write_text(run_id)
        try:
            # Publish the complete ID only if another kernel hasn't claimed this name.
            pointer.hardlink_to(temp)
        except FileExistsError:
            pass
        else:
            print(f"New run: {run_id}")
            return run_id
        finally:
            temp.unlink()
    run_id = pointer.read_text()
    print(
        f"Resuming unfinished run {run_id}. To start over, cancel its Jobs and use a different run_name."
    )
    return run_id


def remember_run(lesson: str, name: str, folder: Path) -> None:
    """Publish the local replay only after its report and pictures are ready."""
    check_name(name)
    report = (folder / "summary.json").resolve(strict=True)
    pointer = RUNS / "replays" / lesson / name
    pointer.parent.mkdir(parents=True, exist_ok=True)
    temp = pointer.with_suffix(f".{uuid4().hex}.tmp")
    temp.write_text(str(report.relative_to(RUNS.resolve())))
    temp.replace(pointer)
    active = RUNS / "in-progress" / lesson / name
    if active.is_file() and active.read_text() == folder.name:
        active.unlink(missing_ok=True)


def previous_report(lesson: str, name: str) -> Path:
    check_name(name)
    examples = {"3.3": "batch-costs", "3.4": "run-limits"}
    if name == "course-example" and lesson in examples:
        report = RUNS.parent.parent / "assets" / examples[lesson] / "recording.json"
    else:
        pointer = RUNS / "replays" / lesson / name
        if not pointer.is_file():
            raise FileNotFoundError(
                f"No completed run for lesson {lesson}, '{name}', on this computer. "
                "Finish the notebook once with LIVE = True, or select a completed run name."
            )
        report = RUNS / pointer.read_text()
    print("Replaying", report)
    return report.resolve(strict=True)
