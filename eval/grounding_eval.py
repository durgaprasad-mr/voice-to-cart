"""Measure the grounding layer on the reviewed dataset.

Three numbers, all computed from ``data/raw_synthetic.csv`` -- no model
calls, so anyone can reproduce them offline:

* ``gold_items_kept``: reviewed cart items whose quantity the transcript
  supports. Anything below 100% would be a false flag on a correct cart.
* ``corrupted_quantity_detected``: each gold item with its quantity
  replaced by a value the transcript never mentions; grounding should
  move every one of these out of the cart.
* ``invented_item_detected``: a plausible extra item (7 kg of an item the
  customer never ordered) added to each gold cart.

Plus the median wall-clock cost of grounding one cart.
"""

import argparse
import csv
import json
import statistics
import time
from pathlib import Path

from src.grounding import ground_cart, supported_quantities
from src.schema import Cart, CartItem

ROOT = Path(__file__).resolve().parents[1]


def load_rows(path: Path) -> list[tuple[str, Cart]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return [
            (row["enhanced_prompt"], Cart.model_validate_json(row["enhanced_completion"]))
            for row in csv.DictReader(source)
        ]


def unsupported_quantity(transcript: str, original: float) -> float:
    supported = supported_quantities(transcript)
    candidate = original * 7 + 3
    while candidate in supported or candidate * 1000 in supported or candidate / 1000 in supported:
        candidate += 1
    return candidate


def evaluate(rows: list[tuple[str, Cart]]) -> dict:
    gold_items = gold_kept = corrupted = corrupted_detected = 0
    invented = invented_detected = 0
    durations = []
    for transcript, cart in rows:
        start = time.perf_counter()
        grounded, removed = ground_cart(cart, transcript)
        durations.append(time.perf_counter() - start)
        gold_items += len(cart.items)
        gold_kept += len(grounded.items)
        assert not removed or len(grounded.items) < len(cart.items)

        for item in cart.items:
            bad = CartItem(
                name=item.name,
                quantity=unsupported_quantity(transcript, float(item.quantity)),
                unit=item.unit,
            )
            corrupted += 1
            _grounded, removed_bad = ground_cart(
                Cart(items=[bad], clarification_questions=[]), transcript
            )
            corrupted_detected += len(removed_bad) == 1

        extra = CartItem(name="groundnut oil", quantity=7, unit="l")
        if 7.0 not in supported_quantities(transcript):
            invented += 1
            _grounded, removed_extra = ground_cart(
                Cart(items=[*cart.items, extra], clarification_questions=[]), transcript
            )
            invented_detected += any(row.name == "groundnut oil" for row in removed_extra)

    return {
        "transcripts": len(rows),
        "gold_items": gold_items,
        "gold_items_kept": gold_kept,
        "gold_items_kept_rate": gold_kept / gold_items if gold_items else 0.0,
        "corrupted_quantities": corrupted,
        "corrupted_quantity_detected": corrupted_detected,
        "corrupted_quantity_detection_rate": (
            corrupted_detected / corrupted if corrupted else 0.0
        ),
        "invented_items": invented,
        "invented_item_detected": invented_detected,
        "invented_item_detection_rate": (
            invented_detected / invented if invented else 0.0
        ),
        "median_grounding_ms_per_cart": round(statistics.median(durations) * 1000, 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=ROOT / "data/raw_synthetic.csv")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(load_rows(args.csv))
    result = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
