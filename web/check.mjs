import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { applyTurns, cartSchema, extractJson, groundCart, scenarios, validateCart } from "./orders.js";
import { FALLBACK_MODEL, makeSite, MODEL, PUBLIC_DAILY_LIMIT, reconcileRequest } from "./worker.mjs";

const [rice, fish, okra, bulk] = scenarios;
const initial = applyTurns(rice.turns.slice(0, 1));
const next = applyTurns(rice.turns.slice(0, 2));
const final = applyTurns(rice.turns);
assert.equal(initial.cart.items.find((item) => item.name === "Sugar").quantity, 500);
assert.equal(next.cart.items.some((item) => item.name === "Sugar"), false);
assert.equal(final.cart.items.find((item) => item.name === "Basmati rice").quantity, 3);
assert.equal(final.cart.clarification_questions.length, 1);
assert.equal(applyTurns(fish.turns).cart.items.some((item) => item.name === "Fish fillets"), false);
assert.equal(applyTurns(okra.turns).cart.items[0].quantity, 0.5);
assert.equal(applyTurns(bulk.turns).cart.items.length, 1);
for (const scenario of scenarios) validateCart(applyTurns(scenario.turns).cart);

const request = (transcript, key = "", customerMessage = "") => new Request("https://example.test/api/reconcile", {
  method: "POST", headers: { "Content-Type": "application/json", "X-Gemini-API-Key": key },
  body: JSON.stringify({ transcript, customerMessage }),
});
assert.equal((await reconcileRequest(request("test"))).status, 401);
assert.equal((await reconcileRequest(request(" ", "test_key"))).status, 400);
assert.equal((await reconcileRequest(request("a".repeat(4001), "test_key"))).status, 400);
assert.equal((await reconcileRequest(request("test", "test_key", "a".repeat(1001)))).status, 400);
const modelResponse = (text) => Response.json({ candidates: [{ content: { parts: [
  { thought: true, text: "model reasoning" },
  { text },
] } }] });
const expectedCart = { ...final.cart, customer_message: "Please deliver after 6 PM." };
const good = await reconcileRequest(request("నాకు 3 kg బాస్మతి rice, 1 kg onions కావాలి", "test_key", "Please deliver after 6 PM."), async (url, options) => {
  const body = JSON.parse(options.body);
  assert.equal(new URL(url).hostname, "generativelanguage.googleapis.com");
  assert.equal(new URL(url).pathname, "/v1beta/models/" + MODEL + ":generateContent");
  assert.equal(options.headers["x-goog-api-key"], "test_key");
  assert.equal(body.contents[0].parts[0].text, "నాకు 3 kg బాస్మతి rice, 1 kg onions కావాలి");
  assert.equal(body.contents[0].parts.length, 1);
  assert.equal(body.generationConfig.responseMimeType, "application/json");
  assert.deepEqual(body.generationConfig.responseJsonSchema, cartSchema);
  return modelResponse(JSON.stringify(final.cart));
});
assert.equal(good.status, 200);
assert.deepEqual((await good.json()).cart, expectedCart);
assert.deepEqual(validateCart(expectedCart), expectedCart);
const invalid = await reconcileRequest(request("test", "test_key"), async () =>
  modelResponse('{"items":[]}'));
assert.equal(invalid.status, 502);
const invalidKey = await reconcileRequest(request("test", "test_key"), async () =>
  Response.json({ error: { details: [{ reason: "API_KEY_INVALID" }] } }, { status: 400 }));
assert.equal(invalidKey.status, 401);
const limited = await reconcileRequest(request("test", "test_key"), async () => new Response(null, { status: 429 }));
assert.equal(limited.status, 429);
const attemptedModels = [];
const recovered = await reconcileRequest(request("3 kg rice, 1 kg onions", "test_key"), async (url) => {
  attemptedModels.push(new URL(url).pathname.split("/").at(-1));
  return attemptedModels.length === 1 ? new Response(null, { status: 503 }) : modelResponse(JSON.stringify(final.cart));
});
assert.deepEqual(attemptedModels, [MODEL + ":generateContent", FALLBACK_MODEL + ":generateContent"]);
assert.deepEqual(await recovered.json(), { cart: final.cart, model: FALLBACK_MODEL });

const database = new DatabaseSync(":memory:");
database.exec(readFileSync(new URL("../drizzle/0000_gemini_daily_usage.sql", import.meta.url), "utf8"));
const shared = {
  GEMINI_API_KEY: "shared_test_key",
  DB: { prepare: (sql) => ({ bind: (...values) => ({ first: () => database.prepare(sql).get(...values), run: () => database.prepare(sql).run(...values) }) }) },
};
let sharedCalls = 0;
const sharedUpstream = async (_url, options) => {
  assert.equal(options.headers["x-goog-api-key"], "shared_test_key");
  sharedCalls += 1;
  return modelResponse(JSON.stringify(final.cart));
};
assert.equal((await reconcileRequest(request(" "), sharedUpstream, shared)).status, 400);
const responses = await Promise.all(Array.from({ length: PUBLIC_DAILY_LIMIT + 2 }, () =>
  reconcileRequest(request("3 kg rice"), sharedUpstream, shared)));
assert.equal(responses.filter(({ status }) => status === 200).length, PUBLIC_DAILY_LIMIT);
assert.equal(responses.filter(({ status }) => status === 429).length, 2);
assert.equal(sharedCalls, PUBLIC_DAILY_LIMIT);
assert.equal((await reconcileRequest(request("3 kg rice, 1 kg onions", "personal_key"), async (_url, options) => {
  assert.equal(options.headers["x-goog-api-key"], "personal_key");
  return modelResponse(JSON.stringify(final.cart));
}, shared)).status, 200);
database.exec("UPDATE gemini_daily_usage SET day = '2020-01-01'");
assert.equal((await reconcileRequest(request("3 kg rice"), sharedUpstream, shared)).status, 200);
assert.equal(database.prepare("SELECT requests FROM gemini_daily_usage").get().requests, 1);
const site = makeSite({ "/": ["text/html", "<h1>Kirana</h1>"] });
assert.equal(await (await site.fetch(new Request("https://example.test/"))).text(), "<h1>Kirana</h1>");
assert.equal((await site.fetch(new Request("https://example.test/missing"))).status, 404);
const config = new Request("https://example.test/api/live-config");
assert.deepEqual(await (await site.fetch(config, shared)).json(), { publicDemo: true });
assert.deepEqual(await (await site.fetch(config, { GEMINI_API_KEY: shared.GEMINI_API_KEY })).json(), { publicDemo: false });
const padded = { "    GEMINI_API_KEY": shared.GEMINI_API_KEY, DB: shared.DB };
assert.deepEqual(await (await site.fetch(config, padded)).json(), { publicDemo: true });
assert.equal((await reconcileRequest(request("3 kg rice"), sharedUpstream, padded)).status, 200);
// Duplicate rows for one item collapse to the latest revision, not a sum.
assert.deepEqual(validateCart({ items: [
  { name: "Basmati rice", quantity: 2, unit: "kg" },
  { name: " basmati  rice ", quantity: 3, unit: "kg" },
  { name: "Onions", quantity: 1, unit: "kg" },
], clarification_questions: [] }).items, [
  { name: "basmati  rice", quantity: 3, unit: "kg" },
  { name: "Onions", quantity: 1, unit: "kg" },
]);
// A failed shared-demo call gives its reserved daily slot back.
const reservedBefore = database.prepare("SELECT requests FROM gemini_daily_usage").get().requests;
assert.equal((await reconcileRequest(request("3 kg rice"), async () => new Response(null, { status: 503 }), shared)).status, 503);
assert.equal((await reconcileRequest(request("3 kg rice"), async () => modelResponse('{"items":[]}'), shared)).status, 502);
assert.equal(database.prepare("SELECT requests FROM gemini_daily_usage").get().requests, reservedBefore);
console.log("Verified four order replays, Gemini schema handling, duplicate collapse, and the shared daily limit with quota refund on failure.");

// Shared grounding vectors: the same cases tests/test_grounding.py runs.
const groundingCases = JSON.parse(
  readFileSync(new URL("../eval/grounding_cases.json", import.meta.url), "utf8"));
for (const testCase of groundingCases) {
  const { cart } = groundCart(testCase.cart, testCase.transcript);
  assert.deepEqual(cart.items, testCase.expected_items, testCase.name);
  assert.deepEqual(cart.clarification_questions, testCase.expected_questions, testCase.name);
}
// Model output wrapped in fences or prose still parses.
assert.deepEqual(JSON.parse(extractJson('```json\n{"items":[]}\n```')), { items: [] });
assert.deepEqual(JSON.parse(extractJson('Cart: {"items":[]} done')), { items: [] });
assert.throws(() => extractJson("no cart here"));
// Any 5xx from the default model falls back, not only 503.
const fallbackModels = [];
const recovered500 = await reconcileRequest(request("3 kg rice, 1 kg onions", "test_key"), async (url) => {
  fallbackModels.push(new URL(url).pathname.split("/").at(-1));
  return fallbackModels.length === 1 ? new Response(null, { status: 500 }) : modelResponse(JSON.stringify(final.cart));
});
assert.equal(recovered500.status, 200);
assert.deepEqual(fallbackModels, [MODEL + ":generateContent", FALLBACK_MODEL + ":generateContent"]);
// A hallucinated quantity is turned into a question end to end.
const hallucinated = await reconcileRequest(request("rice kavali, 1 kg onions", "test_key"), async () =>
  modelResponse(JSON.stringify({ items: [
    { name: "Basmati rice", quantity: 5, unit: "kg" },
    { name: "Onions", quantity: 1, unit: "kg" },
  ], clarification_questions: [] })));
assert.deepEqual((await hallucinated.json()).cart, {
  items: [{ name: "Onions", quantity: 1, unit: "kg" }],
  clarification_questions: ["How much Basmati rice should I add, and in what unit?"],
});
console.log("Verified grounding vectors, JSON extraction, 5xx fallback, and hallucinated-quantity handling.");

// Mocked Gemini failure handling (no real key): the same cases
// tests/test_gemini_parsing.py runs against the Streamlit path.
// Current AQ. auth keys contain a dot and must be accepted like AIza keys.
const aqKey = await reconcileRequest(request("3 kg rice, 1 kg onions", "AQ.test-key_123"),
  async (_url, options) => {
    assert.equal(options.headers["x-goog-api-key"], "AQ.test-key_123");
    return modelResponse(JSON.stringify(final.cart));
  });
assert.equal(aqKey.status, 200);
assert.equal((await reconcileRequest(request("test", "key with spaces"))).status, 401);
// Malformed, empty, truncated, non-JSON, network, and retired-model (404)
// failures on the default model each recover once on the fallback model.
for (const first of [
  () => modelResponse("not a cart"),
  () => modelResponse('{"items":[]}'),
  () => Response.json({ candidates: [] }),
  () => Response.json({ candidates: [{ finishReason: "MAX_TOKENS",
    content: { parts: [{ text: '{"items": [' }] } }] }),
  () => new Response("<html>bad gateway</html>", { status: 200 }),
  () => { throw new TypeError("fetch failed"); },
  () => new Response(null, { status: 404 }),
]) {
  const models = [];
  const recovered = await reconcileRequest(request("3 kg rice, 1 kg onions", "test_key"),
    async (url) => {
      models.push(new URL(url).pathname.split("/").at(-1));
      return models.length === 1 ? first() : modelResponse(JSON.stringify(final.cart));
    });
  assert.equal(recovered.status, 200);
  assert.deepEqual(models, [MODEL + ":generateContent", FALLBACK_MODEL + ":generateContent"]);
  assert.equal((await recovered.json()).model, FALLBACK_MODEL);
}
// Malformed from both models is a 502, never a guessed cart.
let malformedCalls = 0;
const malformedBoth = await reconcileRequest(request("test", "test_key"), async () => {
  malformedCalls += 1;
  return Response.json({ candidates: [] });
});
assert.equal(malformedBoth.status, 502);
assert.equal(malformedCalls, 2);
// Quota, invalid key, and safety blocks are never retried on the fallback:
// the same key/transcript would fail again and burn quota.
for (const [reply, status] of [
  [new Response(null, { status: 429, headers: { "Retry-After": "30" } }), 429],
  [Response.json({ error: { details: [null, { reason: "API_KEY_INVALID" }] } },
    { status: 400 }), 401],
  [Response.json({ promptFeedback: { blockReason: "SAFETY" } }), 422],
  [Response.json({ candidates: [{ finishReason: "SAFETY" }] }), 422],
]) {
  let calls = 0;
  const result = await reconcileRequest(request("test", "test_key"), async () => {
    calls += 1;
    return reply;
  });
  assert.equal(result.status, status);
  assert.equal(calls, 1);
  if (status === 429) assert.equal(result.headers.get("Retry-After"), "30");
}
// A quota answer from the fallback model is still reported as quota.
const fallbackQuota = await reconcileRequest(request("test", "test_key"),
  (() => { let calls = 0; return async () =>
    ++calls === 1 ? new Response(null, { status: 500 }) : new Response(null, { status: 429 }); })());
assert.equal(fallbackQuota.status, 429);
console.log("Verified mocked Gemini handling: AQ. keys, malformed/network/404 fallback, quota, invalid key, and safety block without retry.");
