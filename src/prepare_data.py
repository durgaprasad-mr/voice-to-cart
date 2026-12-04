"""Validate the reviewed CSV and build reproducible conversation splits."""

import argparse
import csv
import json
import random
import sys
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import ValidationError

from schema import Cart, SYSTEM_PROMPT

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = {"enhanced_prompt", "enhanced_completion"}


def near_duplicate(first: str, second: str) -> bool:
    similarity = SequenceMatcher(None, first, second, autojunk=False)
    return similarity.quick_ratio() >= 0.90 and similarity.ratio() >= 0.90


def merge_similar_groups(groups):
    merged = []
    for group in groups:
        neighbors = [
            index for index, existing in enumerate(merged)
            if any(near_duplicate(prompt, other) for prompt, _ in group for other, _ in existing)
        ]
        for index in reversed(neighbors):
            group.extend(merged.pop(index))
        merged.append(group)
    return [[record for _, record in group] for group in merged]


def read_examples(path: Path):
    groups = defaultdict(list)
    seen_prompts = set()
    errors = []
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if len(reader.fieldnames or []) != len(COLUMNS) or set(reader.fieldnames or []) != COLUMNS:
            raise ValueError("CSV must have enhanced_prompt and enhanced_completion columns.")

        for index, row in enumerate(reader, 1):
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError("incorrect number of CSV fields")
                prompt = row["enhanced_prompt"].strip()
                if not prompt:
                    raise ValueError("transcript is empty")
                normalized = " ".join(unicodedata.normalize("NFKC", prompt).casefold().split())
                if normalized in seen_prompts:
                    raise ValueError("duplicate transcript")
                seen_prompts.add(normalized)
                cart = Cart.model_validate_json(row["enhanced_completion"])
                # Keep transcripts with identical reference carts on the same side.
                item_keys = sorted((item.name.casefold(), item.unit.casefold(), item.quantity) for item in cart.items)
                questions = sorted(question.casefold() for question in cart.clarification_questions)
                group_key = (tuple(item_keys), tuple(questions))
                record = {
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": cart.model_dump_json()},
                    ]
                }
                groups[group_key].append((normalized, record))
            except (ValueError, ValidationError) as error:
                errors.append(f"Example {index}: {error}")
    if errors:
        raise ValueError("\n".join(errors))
    return merge_similar_groups(groups.values())


def split_examples(groups, val_size: int, seed: int):
    total = sum(map(len, groups))
    if not 0 < val_size < total:
        raise ValueError(f"Validation size must be between 1 and {total - 1}.")
    random.Random(seed).shuffle(groups)

    # Find an exact-size holdout without dividing any duplicate target group.
    options: dict[int, tuple[int, ...]] = {0: ()}
    for index, group in enumerate(groups):
        for size, selected in tuple(options.items()):
            next_size = size + len(group)
            if next_size <= val_size and next_size not in options:
                options[next_size] = (*selected, index)
        if val_size in options:
            break
    if val_size not in options:
        raise ValueError(f"Cannot build a {val_size}-example holdout without splitting a target group.")

    validation_groups = set(options[val_size])
    train = []
    validation = []
    for index, group in enumerate(groups):
        target = validation if index in validation_groups else train
        target.extend(group)
    return train, validation


def write_jsonl(path: Path, examples) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as target:
        for row in examples:
            target.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=ROOT / "data/raw_synthetic.csv")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--val-size", type=int, default=17)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        train, validation = split_examples(read_examples(args.csv), args.val_size, args.seed)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        write_jsonl(args.out_dir / "train.jsonl", train)
        write_jsonl(args.out_dir / "val.jsonl", validation)
    except (OSError, ValueError, csv.Error) as error:
        sys.exit(str(error))
    print(f"Validated {len(train) + len(validation)} rows. Train: {len(train)}. Validation: {len(validation)}.")


if __name__ == "__main__":
    main()
