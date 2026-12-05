"""Interactive cart reconciliation from typed or Wispr Flow transcripts."""

import csv
import os
from pathlib import Path

import requests
import streamlit as st
from pydantic import ValidationError

from schema import Cart, SYSTEM_PROMPT

DATA_PATH = Path(__file__).resolve().parents[1] / "data/raw_synthetic.csv"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"
STRICT_MODELS = {DEFAULT_MODEL, "openai/gpt-oss-120b"}
GROQ_CART_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit": {"type": "string"},
                },
                "required": ["name", "quantity", "unit"],
                "additionalProperties": False,
            },
        },
        "clarification_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["items", "clarification_questions"],
    "additionalProperties": False,
}


@st.cache_data
def load_examples() -> list[dict[str, str]]:
    with DATA_PATH.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def parse_order(transcript: str, key: str) -> Cart:
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    output = {"response_format": {"type": "json_object"}, "temperature": 0}
    if model in STRICT_MODELS:
        output = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "kirana_cart", "strict": True, "schema": GROQ_CART_SCHEMA},
            },
            "reasoning_effort": "low",
        }
    response = requests.post(
        GROQ_URL,
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": transcript},
            ],
            "max_completion_tokens": 2500,
            **output,
        },
        timeout=25,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return Cart.model_validate_json(content)


def show_cart(cart: Cart, *, key: str) -> None:
    st.subheader("Cart")
    if cart.items:
        st.table([item.model_dump() for item in cart.items])
    else:
        st.write("No confirmed items.")
    if cart.clarification_questions:
        st.subheader("Questions for the customer")
        for index, question in enumerate(cart.clarification_questions, 1):
            st.text(f"{index}. {question}")
    payload = cart.model_dump_json(indent=2)
    with st.expander("JSON"):
        st.code(payload, language="json")
    st.download_button("Download cart JSON", payload, file_name="cart.json", mime="application/json", key=key)


def main() -> None:
    st.set_page_config(page_title="Kirana Order Reconciler", page_icon="🛒")
    st.title("Kirana Order Reconciler")
    st.caption("Reconcile Telugu–English grocery orders, including corrections and cancellations.")
    reviewed, live = st.tabs(["Reviewed examples", "Parse an order"])

    with reviewed:
        examples = load_examples()
        example_index = st.selectbox(
            "Reviewed transcript",
            range(len(examples)),
            format_func=lambda index: f"{index + 1}. {' '.join(examples[index]['enhanced_prompt'].split())[:85]}",
        )
        example = examples[example_index]
        st.text(example["enhanced_prompt"])
        st.caption("Reviewed reference cart")
        show_cart(Cart.model_validate_json(example["enhanced_completion"]), key="download_reference")

    with live:
        st.caption("Focus the transcript box and dictate with Wispr Flow, or type your order.")
        with st.form("parse_order"):
            transcript = st.text_area("Order transcript", height=180, max_chars=4000)
            key = st.text_input("Groq API key", type="password", help="Optional if GROQ_API_KEY is configured.")
            st.caption("Live parsing sends the transcript to Groq.")
            submitted = st.form_submit_button("Parse order", type="primary")
        if submitted:
            st.session_state.pop("live_cart", None)
            key = key.strip() or os.getenv("GROQ_API_KEY", "").strip()
            if not transcript.strip():
                st.warning("Enter an order first.")
            elif not key:
                st.warning("Enter a Groq API key to parse a new order.")
            else:
                try:
                    with st.spinner("Reconciling order…"):
                        st.session_state.live_cart = parse_order(transcript.strip(), key)
                except requests.HTTPError as error:
                    st.error(f"Groq returned HTTP {error.response.status_code}. Check your key and quota.")
                except requests.RequestException:
                    st.error("Could not reach Groq. Try again.")
                except (ValidationError, ValueError, KeyError, IndexError, TypeError):
                    st.error("Groq returned an invalid cart. Try again or add more detail to the order.")
        if "live_cart" in st.session_state:
            show_cart(st.session_state.live_cart, key="download_live")


if __name__ == "__main__":
    main()
