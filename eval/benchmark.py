"""Score the base model and its adapter on the same held-out conversations."""

import argparse
import json
import unicodedata
from collections import Counter
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from src.schema import Cart
from train.finetune_lora import BASE_MODEL, ROOT, load_conversations

UNIT_ALIASES = {
    "grams": "g", "gram": "g", "kilograms": "kg", "kilogram": "kg",
    "kilos": "kg", "kilo": "kg", "pieces": "piece", "pc": "piece", "pcs": "piece",
    "litres": "l", "litre": "l", "liters": "l", "liter": "l", "ml": "ml",
    "packets": "packet", "packs": "pack", "bottles": "bottle", "jars": "jar",
    "bunches": "bunch", "heads": "head", "cans": "can",
}


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def item_counts(cart: Cart) -> Counter:
    counts = Counter()
    for item in cart.items:
        unit = normalize(item.unit)
        unit = UNIT_ALIASES.get(unit, unit)
        quantity = Decimal(str(item.quantity))
        if unit == "kg":
            unit, quantity = "g", quantity * 1000
        if unit == "l":
            unit, quantity = "ml", quantity * 1000
        counts[(normalize(item.name), quantity, unit)] += 1
    return counts


def score(reference: list[Cart], raw_predictions: list[str]) -> dict:
    if not reference or len(reference) != len(raw_predictions):
        raise ValueError("Expected one prediction per reference and at least one reference.")
    totals = Counter()
    for expected, raw in zip(reference, raw_predictions):
        target = item_counts(expected)
        totals["gold_items"] += sum(target.values())
        try:
            predicted = Cart.model_validate_json(raw)
        except ValidationError:
            totals["invalid"] += 1
            continue

        actual = item_counts(predicted)
        gold_questions = Counter(map(normalize, expected.clarification_questions))
        actual_questions = Counter(map(normalize, predicted.clarification_questions))
        totals["predicted_items"] += sum(actual.values())
        totals["matched_items"] += sum((target & actual).values())
        totals["exact_items"] += actual == target
        totals["exact_cart"] += actual == target and actual_questions == gold_questions
        totals["clarification_needed"] += bool(actual_questions) == bool(gold_questions)

    rows = len(reference)
    precision = totals["matched_items"] / totals["predicted_items"] if totals["predicted_items"] else 0.0
    recall = totals["matched_items"] / totals["gold_items"] if totals["gold_items"] else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "examples": rows,
        "invalid_outputs": totals["invalid"],
        "schema_valid_rate": 1 - totals["invalid"] / rows,
        "exact_items_rate": totals["exact_items"] / rows,
        "exact_cart_rate": totals["exact_cart"] / rows,
        "clarification_needed_accuracy": totals["clarification_needed"] / rows,
        "item_precision": precision,
        "item_recall": recall,
        "item_f1": f1,
    }


def generate(model, tokenizer, conversations, max_new_tokens: int) -> list[str]:
    import torch

    model.eval()
    predictions = []
    with torch.inference_mode():
        for messages in conversations:
            inputs = tokenizer.apply_chat_template(
                messages[:-1], tokenize=True, add_generation_prompt=True,
                return_tensors="pt", return_dict=True,
                tokenizer_kwargs={"return_token_type_ids": False},
            ).to(model.device)
            output = model.generate(**inputs, do_sample=False, max_new_tokens=max_new_tokens)
            new_tokens = output[0, inputs["input_ids"].shape[-1] :]
            predictions.append(tokenizer.decode(new_tokens, skip_special_tokens=True).strip())
    return predictions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation-file", type=Path, default=ROOT / "data/val.jsonl")
    parser.add_argument("--base-model", default=BASE_MODEL)
    parser.add_argument("--max-new-tokens", type=int, default=384)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--adapter", help="Local adapter directory or public Hugging Face adapter ID.")
    mode.add_argument("--base-only", action="store_true", help="Measure the base checkpoint without an adapter.")
    mode.add_argument("--check-gold", action="store_true", help="Verify scoring with held-out labels and invalid JSON.")
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive.")
    conversations = load_conversations(args.validation_file)
    conversations = conversations[: args.limit]
    if not conversations:
        parser.error("The validation file is empty.")
    gold = [messages[-1]["content"] for messages in conversations]
    reference = [Cart.model_validate_json(text) for text in gold]
    if args.check_gold:
        valid_check = score(reference, gold)
        invalid_check = score(reference, ["invalid"] * len(gold))
        if valid_check["exact_cart_rate"] != 1 or invalid_check["invalid_outputs"] != len(gold):
            raise RuntimeError("Scoring self-check failed.")
        report = {"gold_fixture": valid_check, "invalid_fixture": invalid_check}
    else:
        import torch
        from peft import PeftConfig, PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if args.adapter:
            adapter_config = PeftConfig.from_pretrained(args.adapter)
            if adapter_config.base_model_name_or_path != args.base_model:
                parser.error(f"Adapter expects base model {adapter_config.base_model_name_or_path!r}. Set --base-model to match.")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cpu":
            torch.set_num_threads(min(torch.get_num_threads(), 4))
        tokenizer = AutoTokenizer.from_pretrained(args.base_model)
        base = AutoModelForCausalLM.from_pretrained(args.base_model).to(device)
        base_predictions = generate(base, tokenizer, conversations, args.max_new_tokens)
        report = {
            "base_model": args.base_model,
            "decoding": "greedy",
            "max_new_tokens": args.max_new_tokens,
            "base": score(reference, base_predictions),
        }
        if args.adapter:
            tuned = PeftModel.from_pretrained(base, args.adapter)
            tuned_predictions = generate(tuned, tokenizer, conversations, args.max_new_tokens)
            report.update(adapter=args.adapter, fine_tuned=score(reference, tuned_predictions))

    result = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
