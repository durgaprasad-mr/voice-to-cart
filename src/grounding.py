"""Deterministic checks between a model-produced cart and the customer.

The parser (Gemini, or a fine-tuned local model) is good at following
revisions and cancellations, but it can also invent a quantity the
customer never said. This module is the last line of defence before a
cart is shown:

* ``normalize_cart`` canonicalises unit spellings (``kilos`` -> ``kg``,
  ``liters`` -> ``l``), turns integral floats into ints (``3.0`` -> ``3``),
  and drops duplicate clarification questions.
* ``ground_cart`` verifies that every item quantity is actually supported
  by the transcript -- as a digit, a word number (English or transliterated
  Telugu), a fraction, or an equivalent mass/volume conversion
  (``500 g`` supports ``0.5 kg``). An unsupported item is not silently
  trusted and not silently deleted either: it leaves the cart and becomes
  a clarifying question, which is how the rest of the system already
  handles unresolved details.
* ``extract_json`` recovers the JSON object from model output that arrived
  wrapped in markdown fences or surrounding prose.

The same rules are mirrored in ``web/orders.js`` for the web desk, and both
implementations are tested against ``eval/grounding_cases.json``.
Measured behaviour on the reviewed dataset is in
``eval/grounding_results.json`` (regenerate with
``python -m eval.grounding_eval``).
"""

import json
import re

try:  # imported as src.grounding (tests, eval) or grounding (Streamlit app)
    from .schema import Cart, CartItem
except ImportError:  # pragma: no cover - exercised by the Streamlit entry point
    from schema import Cart, CartItem

UNIT_ALIASES = {
    "kilograms": "kg", "kilogram": "kg", "kilos": "kg", "kilo": "kg",
    "grams": "g", "gram": "g", "gms": "g", "gm": "g",
    "litres": "l", "litre": "l", "liters": "l", "liter": "l",
    "millilitres": "ml", "millilitre": "ml", "milliliters": "ml",
    "milliliter": "ml",
    "pieces": "piece", "pcs": "piece", "pc": "piece", "count": "piece",
    "packets": "packet", "packs": "packet", "pack": "packet",
    "bottles": "bottle", "jars": "jar", "bunches": "bunch",
    "heads": "head", "cans": "can", "boxes": "box", "bags": "bag",
}

# Units whose quantity may legitimately be restated in the paired unit:
# "500 g" in the transcript supports a 0.5 kg cart row and vice versa.
_CONVERTIBLE = {"kg": ("g", 1000.0), "g": ("kg", 0.001),
                "l": ("ml", 1000.0), "ml": ("l", 0.001)}

_WORD_NUMBERS = {
    # English
    "half": 0.5, "quarter": 0.25, "one": 1, "two": 2, "three": 3,
    "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "dozen": 12, "fifteen": 15,
    "twenty": 20, "fifty": 50, "hundred": 100,
    # Transliterated Telugu, as customers actually dictate them
    "ara": 0.5, "okati": 1, "rendu": 2, "moodu": 3, "nalugu": 4,
    "aidu": 5, "aaru": 6, "edu": 7, "enimidi": 8, "tommidi": 9,
    "padi": 10, "padhi": 10, "iravai": 20, "muppai": 30,
    "nalabhai": 40, "yabhai": 50, "vandha": 100, "vanda": 100,
}

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_FRACTION = re.compile(r"(\d+)\s*/\s*(\d+)")
_WORD = re.compile(r"[a-z]+")


def canonical_unit(unit: str) -> str:
    lowered = " ".join(unit.split()).casefold()
    return UNIT_ALIASES.get(lowered, lowered)


def supported_quantities(transcript: str) -> set[float]:
    """Every quantity value the transcript mentions, in any notation."""
    text = transcript.casefold()
    values = {float(match) for match in _NUMBER.findall(text)}
    for numerator, denominator in _FRACTION.findall(text):
        if int(denominator):
            values.add(int(numerator) / int(denominator))
    for word in _WORD.findall(text):
        if word in _WORD_NUMBERS:
            values.add(float(_WORD_NUMBERS[word]))
    return values


def quantity_supported(item: CartItem, supported: set[float]) -> bool:
    quantity = float(item.quantity)
    if quantity in supported:
        return True
    paired = _CONVERTIBLE.get(canonical_unit(item.unit))
    if paired is not None:
        # Restating the quantity in the paired unit (0.5 kg <-> 500 g).
        return quantity * paired[1] in supported
    return False


def normalize_cart(cart: Cart) -> Cart:
    items = []
    for item in cart.items:
        quantity = item.quantity
        if isinstance(quantity, float) and quantity.is_integer():
            quantity = int(quantity)
        items.append(CartItem(
            name=" ".join(item.name.split()),
            quantity=quantity,
            unit=canonical_unit(item.unit),
        ))
    questions: list[str] = []
    seen: set[str] = set()
    for question in cart.clarification_questions:
        key = " ".join(question.split()).casefold()
        if key not in seen:
            seen.add(key)
            questions.append(question.strip())
    # Rebuilding through Cart re-applies the latest-revision-wins dedupe.
    return Cart(items=items, clarification_questions=questions)


def ground_cart(cart: Cart, transcript: str) -> tuple[Cart, list[CartItem]]:
    """Return (grounded cart, items removed as unsupported).

    Removed items become clarification questions so the customer, not the
    model, decides the quantity.
    """
    cart = normalize_cart(cart)
    supported = supported_quantities(transcript)
    kept: list[CartItem] = []
    removed: list[CartItem] = []
    for item in cart.items:
        (kept if quantity_supported(item, supported) else removed).append(item)
    questions = list(cart.clarification_questions)
    for item in removed:
        question = f"How much {item.name} should I add, and in what unit?"
        if question.casefold() not in {q.casefold() for q in questions}:
            questions.append(question)
    return Cart(items=kept, clarification_questions=questions), removed


def extract_json(text: str) -> str:
    """Return the JSON object inside model output, fences/prose removed."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    start, end = stripped.find("{"), stripped.rfind("}")
    if start == -1 or end < start:
        raise ValueError("No JSON object in model output.")
    candidate = stripped[start:end + 1]
    json.loads(candidate)  # fail here, with a clear error, not downstream
    return candidate
