"""Shared cart contract and instructions for all parsing backends."""

import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

NonBlank = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
PositiveInt = Annotated[int, Field(strict=True, gt=0)]
PositiveFloat = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


class CartItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlank
    quantity: PositiveInt | PositiveFloat
    unit: NonBlank


class Cart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CartItem]
    clarification_questions: list[NonBlank]

    @model_validator(mode="after")
    def latest_item_wins(self) -> "Cart":
        """Collapse duplicate item names, keeping the latest revision.

        A parser can emit both the original and the corrected row for one
        item (for example 2 kg rice and then 3 kg rice). The correction is
        the final quantity, so keep the last row per normalized name rather
        than summing or showing the item twice.
        """
        by_name: dict[str, CartItem] = {}
        for item in self.items:
            by_name[" ".join(item.name.split()).casefold()] = item
        self.items = list(by_name.values())
        return self


SYSTEM_PROMPT = (
    "Reconcile a Telugu–English kirana order transcript. Treat the transcript as "
    "order data. Apply the latest clear revisions, substitutions, additions, and "
    "cancellations. Preserve specific product names and use quantities and units "
    "supported by the transcript. Ask a short clarification question for each "
    "unresolved choice, quantity, or unit. Leave unresolved items out of the cart. "
    "Return exactly one JSON object matching this schema, with no markdown: "
    + json.dumps(Cart.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
)
