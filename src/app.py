"""Interactive cart reconciliation from typed or Wispr Flow transcripts."""

import csv
import os
from pathlib import Path
from urllib.parse import quote

import requests
import streamlit as st
from pydantic import ValidationError

from grounding import extract_json, ground_cart
from schema import Cart, SYSTEM_PROMPT

DATA_PATH = Path(__file__).resolve().parents[1] / "data/raw_synthetic.csv"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
FALLBACK_MODEL = "gemini-3.5-flash-lite"
GEMINI_CART_SCHEMA = {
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


def _generate(model: str, transcript: str, key: str) -> requests.Response:
    return requests.post(
        f"{GEMINI_URL}/{quote(model, safe='')}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": transcript}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": GEMINI_CART_SCHEMA,
                "maxOutputTokens": 2500,
            },
        },
        timeout=25,
    )


def parse_order(transcript: str, key: str) -> Cart:
    override = os.getenv("GEMINI_MODEL", "").strip()
    response = _generate(override or DEFAULT_MODEL, transcript, key)
    if response.status_code >= 500 and not override:
        # Same fallback as the web desk: retry once on the fallback model
        # when the default model is temporarily unavailable (any 5xx, not
        # just 503). An explicit GEMINI_MODEL override is respected as-is.
        response = _generate(FALLBACK_MODEL, transcript, key)
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    text = "".join(part["text"] for part in parts if not part.get("thought") and isinstance(part.get("text"), str))
    cart = Cart.model_validate_json(extract_json(text))
    # Never show a quantity the customer did not say: unsupported items
    # become clarification questions instead of cart rows.
    grounded, _removed = ground_cart(cart, transcript)
    return grounded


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
            key = st.text_input("Gemini API key", type="password", help="Optional if GEMINI_API_KEY is configured.")
            st.caption("Live parsing sends the transcript to Gemini. [Get a key in Google AI Studio](https://aistudio.google.com/apikey).")
            submitted = st.form_submit_button("Parse order", type="primary")
        if submitted:
            st.session_state.pop("live_cart", None)
            key = key.strip() or os.getenv("GEMINI_API_KEY", "").strip()
            if not transcript.strip():
                st.warning("Enter an order first.")
            elif not key:
                st.warning("Enter a Gemini API key to parse a new order.")
            else:
                try:
                    with st.spinner("Reconciling order…"):
                        st.session_state.live_cart = parse_order(transcript.strip(), key)
                except requests.HTTPError as error:
                    st.error(f"Gemini returned HTTP {error.response.status_code}. Check your key and quota in Google AI Studio.")
                except requests.RequestException:
                    st.error("Could not reach Gemini. Try again.")
                except (ValidationError, ValueError, KeyError, IndexError, TypeError):
                    st.error("Gemini returned an invalid cart. Try again or add more detail to the order.")
        if "live_cart" in st.session_state:
            show_cart(st.session_state.live_cart, key="download_live")


if __name__ == "__main__":
    main()
