import { applyTurns, formatQuantity, scenarios, validateCart } from "./orders.js";

const byId = (id) => document.getElementById(id);

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

let selected = scenarios[0];
let step = 1;

function downloadCart(cart) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(cart, null, 2) + "\n"], { type: "application/json" }));
  const link = node("a");
  link.href = url;
  link.download = "kirana-cart.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderCart(target, cart, history = [], showExport = true) {
  const section = node("article", "panel cart-panel");
  const header = node("div", "panel-header");
  header.append(node("h2", "", "Confirmed cart"), node("span", "result-badge", cart.items.length + " items"));
  section.append(header);

  const list = node("div", "cart-list");
  for (const item of cart.items) {
    const row = node("div", "cart-row");
    const name = node("div");
    name.append(node("strong", "", item.name));
    const event = history.findLast((entry) => entry.title === item.name);
    if (event?.type === "change") name.append(node("span", "cart-mark", event.detail));
    row.append(name, node("span", "cart-quantity", formatQuantity(item)));
    list.append(row);
  }
  if (cart.items.length === 0) list.append(node("p", "empty", "No confirmed items yet."));
  section.append(list);
  if (showExport) {
    const exportButton = node("button", "button secondary export", "Download final cart");
    exportButton.type = "button";
    exportButton.addEventListener("click", () => downloadCart(cart));
    section.append(exportButton);
  }
  target.replaceChildren(section);

  if (cart.customer_message) {
    const message = node("article", "panel customer-message");
    message.append(node("h2", "", "Delivery note"), node("p", "", cart.customer_message));
    target.append(message);
  }

  if (cart.clarification_questions.length) {
    const questions = node("article", "panel questions");
    const questionList = node("ul");
    for (const question of cart.clarification_questions) questionList.append(node("li", "", question));
    questions.append(node("h2", "", "Ask the customer"), questionList);
    target.append(questions);
  }

  const currentItems = new Set(cart.items.map(({ name }) => name));
  const cancelled = history.filter((event) => event.type === "remove" && !currentItems.has(event.title));
  if (cancelled.length) {
    const cancelledPanel = node("article", "panel");
    cancelledPanel.append(node("h2", "", "Removed from the order"));
    for (const event of cancelled) {
      const row = node("div", "cart-row cancelled");
      row.append(node("strong", "", event.title), node("span", "cart-quantity", event.detail));
      cancelledPanel.append(row);
    }
    target.append(cancelledPanel);
  }
}

function renderScenarios() {
  const group = byId("scenarios");
  for (const scenario of scenarios) {
    const button = node("button", "scenario");
    button.type = "button";
    button.dataset.scenario = scenario.id;
    button.append(node("strong", "", scenario.title), node("small", "", scenario.category));
    button.addEventListener("click", () => {
      selected = scenario;
      step = 1;
      renderReplay();
      byId("scenario-picker").open = false;
      byId("next").focus();
    });
    group.append(button);
  }
}

function renderReplay() {
  const { cart, history } = applyTurns(selected.turns.slice(0, step));
  const complete = step === selected.turns.length;
  for (const button of byId("scenarios").children) {
    button.setAttribute("aria-pressed", String(button.dataset.scenario === selected.id));
  }

  byId("scenario-title").textContent = selected.title;
  byId("step-label").textContent = complete ? "Order complete" : "Message " + step + " of " + selected.turns.length;
  byId("previous").hidden = step === 1;
  byId("next").textContent = complete ? "Replay sample" : "Next message";

  const metrics = [
    ["Confirmed items", cart.items.length],
    ["Corrections", history.filter(({ type }) => type === "change" || type === "remove").length],
    ["Open questions", cart.clarification_questions.length],
  ];
  byId("metrics").replaceChildren(...metrics.map(([label, number]) => {
    const metric = node("div", "metric");
    metric.append(node("strong", "metric-value", number), node("span", "metric-label", label));
    return metric;
  }));

  byId("transcript").replaceChildren(...selected.turns.slice(0, step).map((turn, index) => {
    const entry = node("div", index === step - 1 ? "message current" : "message");
    entry.append(node("p", "speaker", "Customer · " + (index + 1)), node("p", "quote", turn.text));
    return entry;
  }));

  const labels = { add: "Added", change: "Revised", remove: "Removed", ask: "Question" };
  byId("history").replaceChildren(...history.slice().reverse().map((event) => {
    const row = node("div", "event");
    const info = node("div");
    info.append(node("strong", "", event.title));
    if (event.detail) info.append(node("p", "", event.detail));
    row.append(node("span", "event-tag " + event.type, labels[event.type]), info, node("span", "event-turn", "Message " + event.turn));
    return row;
  }));
  renderCart(byId("order-result"), cart, history, complete);
}

function showView() {
  const hash = location.hash.slice(1);
  const view = ["orders", "live", "evidence"].includes(hash) ? hash : "orders";
  document.querySelectorAll(".view").forEach((section) => { section.hidden = section.id !== view; });
  document.querySelectorAll("nav [data-view]").forEach((link) => {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

byId("previous").addEventListener("click", () => {
  step -= 1;
  renderReplay();
  if (step === 1) byId("next").focus();
});
byId("next").addEventListener("click", () => {
  step = step === selected.turns.length ? 1 : step + 1;
  renderReplay();
});

const orderMessages = byId("order-messages");
const maxOrderLength = byId("draft").maxLength || 4000;
let nextMessageId = 2;

function orderTranscript() {
  return Array.from(orderMessages.querySelectorAll("textarea"), (field) => field.value.trim())
    .filter(Boolean).join("\n\n");
}

function updateOrderLength() {
  const remaining = maxOrderLength - orderTranscript().length;
  const count = byId("order-length");
  const amount = Math.abs(remaining).toLocaleString();
  const unit = Math.abs(remaining) === 1 ? "character" : "characters";
  count.textContent = remaining < 0
    ? `Remove ${amount} ${unit} to build the cart.`
    : `${amount} ${unit} remaining across all messages.`;
  count.classList.toggle("over-limit", remaining < 0);
  byId("submit-live").disabled = byId("order-fields").disabled || remaining < 0;
}

orderMessages.addEventListener("input", updateOrderLength);
updateOrderLength();

function markCartOutdated() {
  const result = byId("live-result");
  if (!result.querySelector(".cart-panel")) return;
  const prompt = node("article", "panel empty-live");
  prompt.append(node("h2", "", "Confirmed cart"), node("p", "", "Build the cart again to apply your changes."));
  result.replaceChildren(prompt);
  byId("live-status").textContent = "Order changed.";
}

byId("add-message").addEventListener("click", () => {
  const lastField = orderMessages.lastElementChild.querySelector("textarea");
  if (!lastField.value.trim()) {
    lastField.focus();
    return;
  }

  const position = orderMessages.children.length + 1;
  const row = node("div", "order-message");
  const heading = node("div", "order-message-header");
  const field = node("textarea");
  field.id = "draft-" + nextMessageId++;
  field.rows = 3;
  field.setAttribute("aria-describedby", "order-length");
  field.maxLength = maxOrderLength;
  field.placeholder = "Wait, make the rice 3 kg…";
  const label = node("label", "", "Customer message " + position);
  label.htmlFor = field.id;
  const remove = node("button", "button secondary remove-message", "Remove");
  remove.type = "button";
  remove.setAttribute("aria-label", "Remove message " + position);
  remove.addEventListener("click", () => {
    const previous = row.previousElementSibling.querySelector("textarea");
    row.remove();
    updateOrderLength();
    for (const [index, message] of Array.from(orderMessages.children).entries()) {
      message.querySelector("label").textContent = "Customer message " + (index + 1);
      message.querySelector(".remove-message")?.setAttribute("aria-label", "Remove message " + (index + 1));
    }
    markCartOutdated();
    previous.focus();
  });
  heading.append(label, remove);
  row.append(heading, field);
  orderMessages.append(row);
  field.focus();
});

byId("order-fields").addEventListener("input", markCartOutdated);

byId("live-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = byId("submit-live");
  if (submit.disabled) return;
  const transcript = orderTranscript();
  const keyField = byId("api-key");
  const key = keyField.value.trim();
  const status = byId("live-status");
  if (!transcript) {
    status.textContent = "Enter an order transcript.";
    byId("draft").focus();
    return;
  }
  if (transcript.length > maxOrderLength) {
    status.textContent = "Shorten the order to 4,000 characters across all messages.";
    return;
  }
  const orderFields = byId("order-fields");
  orderFields.disabled = true;
  submit.disabled = true;
  status.textContent = "Reconciling order…";
  const previousCart = node("article", "panel empty-live");
  previousCart.append(node("h2", "", "Confirmed cart"), node("p", "", "Waiting for the new order."));
  byId("live-result").replaceChildren(previousCart);
  try {
    const headers = { "Content-Type": "application/json" };
    if (key) headers["X-Gemini-API-Key"] = key;
    const response = await fetch("./api/reconcile", {
      method: "POST",
      headers,
      body: JSON.stringify({ transcript, customerMessage: byId("customer-message").value.trim() }),
      // The endpoint may try two models at 25s each; allow for both.
      signal: AbortSignal.timeout(60000),
    });
    // A proxy or deployment error can answer with HTML, not JSON.
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      if (!key && [401, 429].includes(response.status)) {
        keyField.closest("details").open = true;
        keyField.focus();
      }
      throw new Error(data?.error || "The live parser is unavailable. Your messages are still here; try again shortly.");
    }
    if (!data?.cart) throw new Error("The live parser returned an invalid cart. Try again.");
    renderCart(byId("live-result"), validateCart(data.cart));
    status.textContent = "Cart validated against the JSON schema.";
    keyField.value = "";
  } catch (error) {
    // The key stays in the field on failure so a retry needs no retyping;
    // it is cleared above only after a cart comes back.
    status.textContent = error.name === "TimeoutError"
      ? "Gemini took too long to answer. Your messages are still here; try again."
      : error instanceof TypeError
        ? "Could not reach the live parser. Check your connection and try again."
        : error.message;
    previousCart.lastChild.textContent = "No cart was generated for this request.";
  } finally {
    orderFields.disabled = false;
    updateOrderLength();
  }
});

renderScenarios();
renderReplay();
showView();
window.addEventListener("hashchange", showView);

async function showLiveAccess() {
  try {
    const response = await fetch("./api/live-config");
    if (response.ok && (await response.json()).publicDemo) {
      byId("live-access").textContent = "The shared Gemini demo is available without a key, up to its daily limit.";
      byId("key-summary").textContent = "Use my own Gemini key (optional)";
    }
  } catch {
    // The form still reports the current access status when submitted.
  }
}
showLiveAccess();

async function showBaseline() {
  try {
    const response = await fetch("./baseline.json");
    if (!response.ok) return;
    const report = await response.json();
    const el = byId("baseline");
    el.append(node("h2", "", "Measured Qwen2.5 base model"));
    el.append(node("p", "", "Greedy decoding on " + report.base.examples + " synthetic holdout orders. These results describe the base checkpoint."));
    const metrics = node("div", "baseline-metrics");
    for (const [label, value] of [
      ["Schema valid", report.base.schema_valid_rate],
      ["Exact item match", report.base.exact_items_rate],
      ["Item F1", report.base.item_f1],
    ]) {
      const metric = node("div");
      metric.append(node("strong", "", Math.round(value * 100) + "%"), node("span", "", label));
      metrics.append(metric);
    }
    el.append(metrics);
    const reportLink = node("a", "", "Open measured results (JSON)");
    reportLink.href = "./baseline.json";
    const linkRow = node("p");
    linkRow.append(reportLink);
    el.append(linkRow);
  } catch {
    // The evidence page remains usable before a model run has been recorded.
  }
}
showBaseline();
