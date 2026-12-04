"""Train a 4-bit QLoRA adapter on the prepared kirana conversations."""

import argparse
import json
from pathlib import Path

from src.schema import Cart

BASE_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
ROOT = Path(__file__).resolve().parents[1]


def load_conversations(path: Path) -> list[list[dict[str, str]]]:
    with path.open(encoding="utf-8") as source:
        return [json.loads(line)["messages"] for line in source if line.strip()]


def tokenize_conversation(tokenizer, messages, max_length: int) -> dict[str, list[int]]:
    prompt_text = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
    full_text = tokenizer.apply_chat_template(messages, tokenize=False)
    if not full_text.startswith(prompt_text):
        raise ValueError("Chat template does not preserve the assistant generation prefix.")
    prompt_ids = tokenizer.encode(prompt_text, add_special_tokens=False)
    # Train on the response and its end-of-turn token, including the full JSON.
    response_ids = tokenizer.encode(full_text[len(prompt_text) :], add_special_tokens=False)
    input_ids = prompt_ids + response_ids
    if not response_ids or len(input_ids) > max_length:
        raise ValueError(f"Conversation has {len(input_ids)} tokens. Increase --max-length above {max_length}.")
    return {"input_ids": input_ids, "labels": [-100] * len(prompt_ids) + response_ids}


def tokenized_split(tokenizer, path: Path, max_length: int):
    records = []
    for messages in load_conversations(path):
        Cart.model_validate_json(messages[-1]["content"])
        records.append(tokenize_conversation(tokenizer, messages, max_length))
    if not records:
        raise ValueError(f"No conversations in {path}. Run python src/prepare_data.py first.")
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-model", default=BASE_MODEL)
    parser.add_argument("--train-file", type=Path, default=ROOT / "data/train.jsonl")
    parser.add_argument("--val-file", type=Path, default=ROOT / "data/val.jsonl")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "models/kirana-qlora")
    parser.add_argument("--max-length", type=int, default=1536)
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        DataCollatorForSeq2Seq,
        Trainer,
        TrainingArguments,
        set_seed,
    )

    if not torch.cuda.is_available():
        parser.exit(1, "QLoRA training requires a CUDA-enabled NVIDIA GPU. See the README for setup.\n")

    set_seed(args.seed)
    compute_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    training = tokenized_split(tokenizer, args.train_file, args.max_length)
    validation = tokenized_split(tokenizer, args.val_file, args.max_length)

    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=compute_dtype,
        ),
        device_map={"": torch.cuda.current_device()},
        dtype=compute_dtype,
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, gradient_checkpointing_kwargs={"use_reentrant": False})
    model = get_peft_model(
        model,
        LoraConfig(
            r=16,
            lora_alpha=32,
            lora_dropout=0.05,
            target_modules="all-linear",
            bias="none",
            task_type="CAUSAL_LM",
        ),
    )
    model.print_trainable_parameters()
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(args.output_dir),
            per_device_train_batch_size=1,
            per_device_eval_batch_size=1,
            gradient_accumulation_steps=4,
            num_train_epochs=args.epochs,
            learning_rate=2e-4,
            eval_strategy="epoch",
            save_strategy="no",
            logging_steps=10,
            bf16=compute_dtype == torch.bfloat16,
            seed=args.seed,
            report_to="none",
            remove_unused_columns=False,
        ),
        train_dataset=training,
        eval_dataset=validation,
        data_collator=DataCollatorForSeq2Seq(tokenizer, label_pad_token_id=-100, pad_to_multiple_of=8),
        processing_class=tokenizer,
    )
    trainer.train()
    trainer.save_model(str(args.output_dir))
    tokenizer.save_pretrained(args.output_dir)


if __name__ == "__main__":
    main()
