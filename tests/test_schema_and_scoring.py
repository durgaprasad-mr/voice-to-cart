import pytest
from pydantic import ValidationError

from eval.benchmark import item_counts, score
from src.schema import Cart


def cart(items, questions=()):
    return Cart.model_validate({"items": items, "clarification_questions": list(questions)})


def test_latest_revision_wins_over_the_original_row():
    result = cart([
        {"name": "Basmati rice", "quantity": 2, "unit": "kg"},
        {"name": " basmati  rice ", "quantity": 3, "unit": "kg"},
    ])
    assert len(result.items) == 1
    assert result.items[0].quantity == 3


@pytest.mark.parametrize(
    "items",
    [[{"name": "rice", "quantity": 0, "unit": "kg"}],
     [{"name": "rice", "quantity": -1, "unit": "kg"}],
     [{"name": " ", "quantity": 1, "unit": "kg"}],
     [{"name": "rice", "quantity": "2", "unit": "kg"}],
     [{"name": "rice", "quantity": 1, "unit": "kg", "price": 40}]],
)
def test_schema_rejects_invalid_items(items):
    with pytest.raises(ValidationError):
        cart(items)


def test_scorer_treats_500g_and_half_kg_as_the_same_item():
    reference = [cart([{"name": "tomatoes", "quantity": 0.5, "unit": "kg"}])]
    report = score(reference, ['{"items": [{"name": "Tomatoes", "quantity": 500,'
                               ' "unit": "grams"}], "clarification_questions": []}'])
    assert report["exact_cart_rate"] == 1
    assert report["item_f1"] == 1


def test_scorer_counts_invalid_output_and_missed_items():
    reference = [cart([{"name": "rice", "quantity": 2, "unit": "kg"}],
                      ["How much coriander?"])]
    report = score(reference, ["not json"])
    assert report["invalid_outputs"] == 1
    assert report["item_recall"] == 0
    assert report["clarification_needed_accuracy"] == 0


def test_scorer_partial_credit_is_precision_and_recall():
    reference = [cart([{"name": "rice", "quantity": 2, "unit": "kg"},
                       {"name": "onions", "quantity": 1, "unit": "kg"}])]
    report = score(reference, ['{"items": [{"name": "rice", "quantity": 2,'
                               ' "unit": "kg"}, {"name": "sugar", "quantity": 1,'
                               ' "unit": "kg"}], "clarification_questions": []}'])
    assert report["item_precision"] == 0.5
    assert report["item_recall"] == 0.5
    assert report["exact_items_rate"] == 0


def test_item_counts_normalizes_units():
    counts = item_counts(cart([{"name": "milk", "quantity": 1, "unit": "liters"}]))
    assert list(counts.values()) == [1]
    assert list(counts)[0][1:] == (1000, "ml")
