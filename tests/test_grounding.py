import json
from pathlib import Path

import pytest

from src.grounding import (
    canonical_unit,
    extract_json,
    ground_cart,
    normalize_cart,
    supported_quantities,
)
from src.schema import Cart

CASES = json.loads(
    (Path(__file__).parents[1] / "eval/grounding_cases.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_shared_grounding_cases(case):
    """Same vectors web/check.mjs runs against the JavaScript mirror."""
    grounded, _removed = ground_cart(Cart.model_validate(case["cart"]), case["transcript"])
    assert [item.model_dump() for item in grounded.items] == case["expected_items"]
    assert grounded.clarification_questions == case["expected_questions"]


def test_supported_quantities_reads_every_notation():
    values = supported_quantities("2 kg rice, half kg dal, 1/4 kg salt, rendu packets, 500g sugar")
    assert {2.0, 0.5, 0.25, 500.0} <= values


def test_grounding_reports_what_it_removed():
    cart = Cart.model_validate(
        {"items": [{"name": "rice", "quantity": 9, "unit": "kg"}],
         "clarification_questions": []}
    )
    grounded, removed = ground_cart(cart, "rice kavali")
    assert grounded.items == []
    assert [item.name for item in removed] == ["rice"]
    assert grounded.clarification_questions == [
        "How much rice should I add, and in what unit?"
    ]


def test_normalize_makes_integral_floats_ints():
    cart = Cart.model_validate(
        {"items": [{"name": " rice ", "quantity": 3.0, "unit": "Kilos"}],
         "clarification_questions": []}
    )
    item = normalize_cart(cart).items[0]
    assert (item.name, item.quantity, item.unit) == ("rice", 3, "kg")
    assert isinstance(item.quantity, int)


@pytest.mark.parametrize(
    "unit,expected",
    [("liters", "l"), ("Litres", "l"), ("grams", "g"), ("pcs", "piece"),
     ("packets", "packet"), ("bunch", "bunch"), ("dozen", "dozen")],
)
def test_canonical_unit(unit, expected):
    assert canonical_unit(unit) == expected


@pytest.mark.parametrize(
    "text",
    ['{"items": [], "clarification_questions": []}',
     '```json\n{"items": [], "clarification_questions": []}\n```',
     'Here is the cart: {"items": [], "clarification_questions": []} Done.'],
)
def test_extract_json_recovers_the_object(text):
    assert json.loads(extract_json(text)) == {"items": [], "clarification_questions": []}


def test_extract_json_rejects_output_without_an_object():
    with pytest.raises(ValueError):
        extract_json("I could not parse that order.")
