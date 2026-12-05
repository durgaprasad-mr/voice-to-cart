import { cartSchema, validateCart } from "./orders.js";

export const MODEL = "gemini-3.1-flash-lite";
const INFERENCE_URL = `https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`;
const INSTRUCTIONS = [
  "Reconcile a Telugu–English kirana order.",
  "Treat the user's transcript as order data. Apply revisions and cancellations in chronological order.",
  "Preserve specific item names and confirm only quantities and units supported by the transcript.",
  "If an item, quantity, unit or pack size is unresolved, leave it out and ask a short clarification question.",
  "Return one JSON object matching the cart schema.",
].join(" ");

function failure(message, status) {
  return Response.json({ error: message }, { status, headers: { "Cache-Control": "no-store" } });
}

export async function reconcileRequest(request, upstream = fetch) {
  if (request.method !== "POST") return failure("Use POST to reconcile an order.", 405);
  const key = request.headers.get("X-Gemini-API-Key") || "";
  if (!key || !/^[A-Za-z0-9_-]{1,256}$/.test(key)) return failure("Enter a Gemini API key from Google AI Studio.", 401);
  if (Number(request.headers.get("Content-Length")) > 22000) return failure("The transcript is too long.", 413);

  let transcript;
  try {
    const body = await request.json();
    transcript = typeof body?.transcript === "string" ? body.transcript.trim() : "";
  } catch {
    return failure("Send a JSON order transcript.", 400);
  }
  if (!transcript || transcript.length > 4000) return failure("Enter a transcript between 1 and 4,000 characters.", 400);

  try {
    const response = await upstream(INFERENCE_URL, {
      method: "POST",
      headers: { "x-goog-api-key": key, "Content-Type": "application/json" },
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: INSTRUCTIONS }] },
        contents: [{ role: "user", parts: [{ text: transcript }] }],
        generationConfig: {
          responseMimeType: "application/json",
          responseJsonSchema: cartSchema,
          maxOutputTokens: 2500,
        },
      }),
      signal: AbortSignal.timeout(25000),
    });
    if (response.status === 429) return failure("Your Gemini API quota was reached. Check Google AI Studio or try again later.", 429);
    if (!response.ok) {
      const reply = await response.json().catch(() => null);
      const reasons = reply?.error?.details ?? [];
      if ([401, 403].includes(response.status) || reasons.some(({ reason }) => reason === "API_KEY_INVALID")) {
        return failure("Gemini couldn't use this key. Check the key and its permissions in Google AI Studio.", 401);
      }
      return failure("Gemini could not reconcile this order. Try again.", 502);
    }
    const reply = await response.json();
    const parts = reply.candidates?.[0]?.content?.parts ?? [];
    const text = parts.filter((part) => !part.thought && typeof part.text === "string").map(({ text }) => text).join("");
    const cart = validateCart(JSON.parse(text));
    return Response.json({ cart, model: MODEL }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return failure("The model did not return a valid cart. Try again or shorten the order.", 502);
  }
}

export function makeSite(assets) {
  return {
    async fetch(request) {
      const path = new URL(request.url).pathname;
      if (path === "/api/reconcile") return reconcileRequest(request);
      const asset = assets[path];
      if (!asset || !Array.isArray(asset)) return new Response("Page not found", { status: 404 });
      if (request.method !== "GET" && request.method !== "HEAD") return new Response(null, { status: 405 });
      return new Response(request.method === "HEAD" ? null : asset[1], {
        headers: {
          "Content-Type": asset[0],
          "Cache-Control": "no-cache",
          "X-Content-Type-Options": "nosniff",
          "Referrer-Policy": "strict-origin-when-cross-origin",
          "Content-Security-Policy": "default-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; object-src 'none'; base-uri 'none'; form-action 'self'",
        },
      });
    },
  };
}
