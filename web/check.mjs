import assert from "node:assert/strict";
import { applyTurns, cartSchema, scenarios, validateCart } from "./orders.js";
import { makeSite, MODEL, reconcileRequest } from "./worker.mjs";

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

const request = (transcript, key = "") => new Request("https://example.test/api/reconcile", {
  method: "POST", headers: { "Content-Type": "application/json", "X-Gemini-API-Key": key },
  body: JSON.stringify({ transcript }),
});
assert.equal((await reconcileRequest(request("test"))).status, 401);
assert.equal((await reconcileRequest(request(" ", "test_key"))).status, 400);
assert.equal((await reconcileRequest(request("a".repeat(4001), "test_key"))).status, 400);
const modelResponse = (text) => Response.json({ candidates: [{ content: { parts: [
  { thought: true, text: "model reasoning" },
  { text },
] } }] });
const good = await reconcileRequest(request("నాకు బాస్మతి rice కావాలి", "test_key"), async (url, options) => {
  const body = JSON.parse(options.body);
  assert.equal(new URL(url).hostname, "generativelanguage.googleapis.com");
  assert.equal(new URL(url).pathname, "/v1beta/models/" + MODEL + ":generateContent");
  assert.equal(options.headers["x-goog-api-key"], "test_key");
  assert.equal(body.contents[0].parts[0].text, "నాకు బాస్మతి rice కావాలి");
  assert.equal(body.generationConfig.responseMimeType, "application/json");
  assert.deepEqual(body.generationConfig.responseJsonSchema, cartSchema);
  return modelResponse(JSON.stringify(final.cart));
});
assert.equal(good.status, 200);
assert.deepEqual((await good.json()).cart, final.cart);
const invalid = await reconcileRequest(request("test", "test_key"), async () =>
  modelResponse('{"items":[]}'));
assert.equal(invalid.status, 502);
const invalidKey = await reconcileRequest(request("test", "test_key"), async () =>
  Response.json({ error: { details: [{ reason: "API_KEY_INVALID" }] } }, { status: 400 }));
assert.equal(invalidKey.status, 401);
const limited = await reconcileRequest(request("test", "test_key"), async () => new Response(null, { status: 429 }));
assert.equal(limited.status, 429);
const site = makeSite({ "/": ["text/html", "<h1>Kirana</h1>"] });
assert.equal(await (await site.fetch(new Request("https://example.test/"))).text(), "<h1>Kirana</h1>");
assert.equal((await site.fetch(new Request("https://example.test/missing"))).status, 404);
console.log("Verified four order replays, API schema handling, and static serving.");
