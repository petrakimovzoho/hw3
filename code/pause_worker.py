"""Run inside the Module 1 container. Pause between pictures for the cancellation demo."""

import signal
import sys
from pathlib import Path

from batch_inference import draw_illustration, load_image_model, load_kids, write_text


def run(csv_path: Path, output: Path, pause_after: int, order_count: int) -> None:
    """Draw the assigned orders and pause at the cancellation checkpoint."""
    kids = load_kids(order_count, csv_path)
    model = load_image_model()
    for number, kid in enumerate(kids, start=1):
        folder = output / "cards" / kid.id
        folder.mkdir(parents=True, exist_ok=True)
        card = write_text(kid)
        (folder / "card.json").write_text(card.model_dump_json(indent=2))
        picture = draw_illustration(model, card.image_prompt)
        picture.save(folder / "illustration.png")
        print(f"Saved {number}/{len(kids)}: {kid.name} ({kid.id})", flush=True)
        if number == pause_after:
            print("Paused for the demo. Cancel this Job from the notebook.", flush=True)
            signal.pause()


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
