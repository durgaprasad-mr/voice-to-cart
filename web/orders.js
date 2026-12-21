const item = (name, quantity, unit) => ({ name, quantity, unit });

export const scenarios = [
  {
    id: "rice",
    title: "Rice, revised",
    category: "Quantity correction",
    turns: [
      {
        text: "Naku 2 kg Basmati rice kavali, mariyu 500 g sugar.",
        actions: [
          { type: "set", item: item("Basmati rice", 2, "kg") },
          { type: "set", item: item("Sugar", 500, "g") },
        ],
      },
      {
        text: "Wait, sugar vaddu le, danini remove cheyyi. Instead, 1 kg onions add cheyyi.",
        actions: [
          { type: "remove", name: "Sugar" },
          { type: "set", item: item("Onions", 1, "kg") },
        ],
      },
      {
        text: "Rice quantity 3 kg కి మార్చండి. Kothimeera kuda add cheyyi.",
        actions: [
          { type: "set", item: item("Basmati rice", 3, "kg") },
          { type: "ask", question: "How much coriander should I add, and in what unit?" },
        ],
      },
    ],
  },
  {
    id: "fish",
    title: "Fish swap",
    category: "Substitution",
    turns: [
      { text: "Order update: 1 kg fish fillets.", actions: [{ type: "set", item: item("Fish fillets", 1, "kg") }] },
      {
        text: "Cancel. Add 1 kg whole fish (రోహు చేప). Cleaned or not? Cleaned please.",
        actions: [
          { type: "remove", name: "Fish fillets" },
          { type: "set", item: item("రోహు చేప (Whole Fish, Cleaned)", 1, "kg") },
        ],
      },
      { text: "And 1 lemon (నిమ్మకాయ). Just one lemon.", actions: [{ type: "set", item: item("నిమ్మకాయ (Lemon)", 1, "piece") }] },
    ],
  },
  {
    id: "okra",
    title: "Half a kilo",
    category: "Mixed units",
    turns: [
      { text: "I need 1 kg బెండకాయ (okra).", actions: [{ type: "set", item: item("బెండకాయ (Okra)", 1, "kg") }] },
      {
        text: "Change the okra to half kg. And add 1 bunch కొత్తిమీర (coriander).",
        actions: [
          { type: "set", item: item("బెండకాయ (Okra)", 0.5, "kg") },
          { type: "set", item: item("కొత్తిమీర (Coriander)", 1, "bunch") },
        ],
      },
      { text: "Also, I forgot to ask for 250 g వెల్లుల్లి (garlic).", actions: [{ type: "set", item: item("వెల్లుల్లి (Garlic)", 250, "g") }] },
    ],
  },
  {
    id: "bulk",
    title: "Bulk order",
    category: "Missing pack size",
    turns: [
      {
        text: "Please add 50 kg Basmati rice and 10 kg raw ginger (allam).",
        actions: [
          { type: "set", item: item("Basmati rice", 50, "kg") },
          { type: "set", item: item("Raw ginger", 10, "kg") },
        ],
      },
      {
        text: "Wait, actually make that 60 kg rice. Remove the ginger for now.",
        actions: [
          { type: "set", item: item("Basmati rice", 60, "kg") },
          { type: "remove", name: "Raw ginger" },
        ],
      },
      {
        text: "Instead, add 5 packets of turmeric powder (pasupu). How many grams in each packet? I didn't specify.",
        actions: [{ type: "ask", question: "How many grams should each of the five turmeric packets contain?" }],
      },
    ],
  },
];

export const formatQuantity = ({ quantity, unit }) => quantity + " " + unit;

export function applyTurns(turns) {
  const items = new Map();
  const questions = [];
  const history = [];
  turns.forEach(({ actions }, index) => {
    for (const action of actions) {
      const turn = index + 1;
      if (action.type === "ask") {
        questions.push(action.question);
        history.push({ type: "ask", title: action.question, detail: "", turn });
      } else if (action.type === "remove") {
        const previous = items.get(action.name);
        if (!previous) throw new Error("Cannot remove a missing item.");
        items.delete(action.name);
        history.push({ type: "remove", title: action.name, detail: formatQuantity(previous) + " removed", turn });
      } else {
        const current = action.item;
        const previous = items.get(current.name);
        items.set(current.name, current);
        history.push({
          type: previous ? "change" : "add",
          title: current.name,
          detail: previous
            ? formatQuantity(previous) + " → " + formatQuantity(current)
            : formatQuantity(current) + " added",
          turn,
        });
      }
    }
  });
  return { cart: { items: [...items.values()], clarification_questions: questions }, history };
}

export const cartSchema = {
  type: "object",
  properties: {
    items: {
      type: "array",
      items: {
        type: "object",
        properties: { name: { type: "string" }, quantity: { type: "number" }, unit: { type: "string" } },
        required: ["name", "quantity", "unit"],
        additionalProperties: false,
      },
    },
    clarification_questions: { type: "array", items: { type: "string" } },
  },
  required: ["items", "clarification_questions"],
  additionalProperties: false,
};

export function validateCart(cart) {
  const nonBlank = (value) => typeof value === "string" && value.trim().length > 0;
  const itemKeys = ["name", "quantity", "unit"];
  const hasDeliveryNote = cart && Object.hasOwn(cart, "customer_message");
  if (
    !cart || Object.keys(cart).length !== (hasDeliveryNote ? 3 : 2) ||
    (hasDeliveryNote && !nonBlank(cart.customer_message)) || !Array.isArray(cart.items) ||
    !Array.isArray(cart.clarification_questions) || !cart.clarification_questions.every(nonBlank) ||
    !cart.items.every((row) => row && Object.keys(row).length === itemKeys.length &&
      nonBlank(row.name) && nonBlank(row.unit) && Number.isFinite(row.quantity) && row.quantity > 0)
  ) {
    throw new Error("Invalid cart response.");
  }
  // Collapse duplicate item names, keeping the latest revision: a parser
  // can emit both the original and corrected row for one item, and the
  // correction is the final quantity (not a sum, not two rows).
  const byName = new Map();
  for (const row of cart.items) byName.set(row.name.trim().replace(/\s+/g, " ").toLowerCase(),
    { ...row, name: row.name.trim(), unit: row.unit.trim() });
  return { ...cart, items: [...byName.values()] };
}
