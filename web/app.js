import { applyTurns, formatQuantity, scenarios, validateCart } from "./orders.js";

const byId = (id) => document.getElementById(id);

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

let selected = scenarios[0];
let step = selected.turns.length;

function downloadCart(cart) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(cart, null, 2) + "\n"], { type: "application/json" }));
  const link = node("a");
  link.href = url;
  link.download = "kirana-cart.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderCart(target, cart, history = []) {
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
  const exportButton = node("button", "button secondary export", "Download cart JSON");
  exportButton.type = "button";
  exportButton.addEventListener("click", () => downloadCart(cart));
  section.append(exportButton);
  target.replaceChildren(section);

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
      step = scenario.turns.length;
      renderReplay();
    });
    group.append(button);
  }
}

function renderReplay() {
  const { cart, history } = applyTurns(selected.turns.slice(0, step));
  for (const button of byId("scenarios").children) {
    button.setAttribute("aria-pressed", String(button.dataset.scenario === selected.id));
  }

  byId("scenario-title").textContent = selected.title;
  byId("step-label").textContent = step + " / " + selected.turns.length + " messages";
  byId("previous").disabled = step <= 1;
  byId("next").disabled = step === selected.turns.length;
  byId("next").textContent = step === selected.turns.length ? "Order complete" : "Next message";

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

  byId("transcript").replaceChildren(...selected.turns.map((turn, index) => {
    const state = index === step - 1 ? " current" : index >= step ? " pending" : "";
    const entry = node("div", "message" + state);
    entry.append(node("p", "speaker", "Customer · " + (index + 1)), node("p", "quote", index < step ? turn.text : "Next customer message"));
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
  renderCart(byId("order-result"), cart, history);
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

byId("restart").addEventListener("click", () => { step = 1; renderReplay(); });
byId("previous").addEventListener("click", () => { step -= 1; renderReplay(); });
byId("next").addEventListener("click", () => { step += 1; renderReplay(); });
byId("load-draft").addEventListener("click", () => {
  byId("draft").value = selected.turns.map(({ text }) => text).join("\n");
  byId("draft").focus();
});

byId("live-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const transcript = byId("draft").value.trim();
  const keyField = byId("api-key");
  const key = keyField.value.trim();
  const status = byId("live-status");
  if (!transcript) {
    status.textContent = "Enter an order transcript.";
    byId("draft").focus();
    return;
  }
  if (!key) {
    keyField.closest("details").open = true;
    keyField.focus();
    status.textContent = "Enter a Groq API key for live parsing. Practice orders are available without a key.";
    return;
  }
  const submit = byId("submit-live");
  submit.disabled = true;
  status.textContent = "Reconciling order…";
  const previousCart = node("article", "panel empty-live");
  previousCart.append(node("h2", "", "Confirmed cart"), node("p", "", "Waiting for the new order."));
  byId("live-result").replaceChildren(previousCart);
  try {
    const response = await fetch("./api/reconcile", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Groq-API-Key": key },
      body: JSON.stringify({ transcript }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The live parser is unavailable.");
    renderCart(byId("live-result"), validateCart(data.cart));
    status.textContent = "Cart validated against the JSON schema.";
    keyField.value = "";
  } catch (error) {
    status.textContent = error.message;
    previousCart.lastChild.textContent = "No cart was generated for this request.";
  } finally {
    submit.disabled = false;
  }
});

renderScenarios();
renderReplay();
showView();
window.addEventListener("hashchange", showView);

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
