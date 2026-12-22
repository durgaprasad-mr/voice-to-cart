# Kirana Order Reconciler

![Telugu–English orders](https://img.shields.io/badge/orders-Telugu%E2%80%93English-1F7A4D)
![Gemini structured output](https://img.shields.io/badge/Gemini-structured%20output-4285F4)
![Cart reconciliation](https://img.shields.io/badge/cart-reconciliation-F2A93B)
![Streamlit](https://img.shields.io/badge/Streamlit-app-FF4B4B)
![MIT license](https://img.shields.io/badge/license-MIT-555555)

[Open the live Kirana Order Desk](https://voice-to-cart-ruben-6661.vercel.app/) — sample orders and evidence need no key; live parsing uses your own Gemini API key.

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/durgaprasad-mr/voice-to-cart?quickstart=1)

Turns Telugu–English kirana voice orders into structured carts — tracking quantity changes, cancellations, and clarifying questions.

> **Built for the Scaler × Wispr Flow India Runs on Voice hackathon.**

## What it does

A customer speaks or types an order the way people actually order from a
kirana shop: mixed Telugu and English, then corrections — "make it 3 kg",
"sugar vaddu" (no sugar), "add coriander" with no quantity. This project
reconciles that whole conversation into one clean cart: the latest quantity
wins, cancelled items leave, and anything unresolved becomes a clarifying
question for the customer instead of a guessed item. The final cart can be
downloaded as JSON.

## How it works

![How it works: speak the order, parse corrections and cancellations, review the reconciled cart, confirm and download](docs/how-it-works.gif)

### Recorded run

Screen recording of the web desk running locally: the sample order replays
message by message — sugar is removed, onions are added, rice is revised
from 2 kg to 3 kg, and the missing coriander quantity becomes a question.

![Realtime demo: order messages replay and the cart updates with corrections](docs/live-demo.gif)

![Raw screenshot of the completed order with the confirmed cart](docs/live-demo.png)

1. **Speak** — dictate with Wispr Flow or type each customer message.
2. **Parse** — Gemini reads the full transcript with a JSON Schema
   (structured output) and a prompt with two worked examples, applying
   revisions and cancellations in order. If the default model is
   unavailable (a 5xx, a network error, or a retired model name) or
   returns output that is not a usable cart, the request retries once on
   a fallback model, in both the web desk and the Streamlit app. Quota,
   invalid-key, and safety-block failures are not retried, since the same
   key or transcript would fail the same way.
3. **Ground** — a deterministic check (no model call) verifies every
   quantity in the returned cart against the transcript. A quantity the
   customer never said — as a digit, a word number, a fraction, or a
   mass/volume restatement like 500 g for 0.5 kg — is not trusted: the
   item leaves the cart and becomes a clarifying question. Unit
   spellings canonicalise (`kilos` → `kg`, `liters` → `l`), duplicate
   rows collapse to the latest revision, and duplicate questions merge.
4. **Cart** — validated, grounded items only; unresolved details are
   questions, not guesses.
5. **Confirm** — review the cart and questions, then download the JSON.

Sample orders replay without any credentials. Live parsing uses your own
Gemini API key, or a shared demo allowance of 25 requests per day; a failed
shared-demo call gives its slot back instead of burning the quota.

## Quick start

Web desk checks and bundle (Node.js 24):

```bash
npm --prefix web run check   # order replays, schema handling, daily limit
npm --prefix web run build   # bundles the desk into dist/server/
```

Streamlit app (Python 3.10+):

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run src/app.py
```

Reviewed examples work without a key. For live parsing, enter your own
Gemini API key in the app or set `GEMINI_API_KEY`. New `AQ.` auth keys
and older `AIza` standard keys are both accepted; the key is sent with
the request and is not saved.

## Measured: grounding layer

`python -m eval.grounding_eval` recomputes these offline from the
117 reviewed transcripts — no model calls. Full output:
[`eval/grounding_results.json`](eval/grounding_results.json).

| Check | Result |
| --- | --- |
| Reviewed cart items kept (no false flags) | 261 / 261 |
| Items with a deliberately corrupted quantity caught | 261 / 261 |
| Invented items added to a cart caught | 117 / 117 |
| Median grounding cost per cart | about 0.04 ms |

Read the middle two rows for what they are: the corrupted quantities are
unsupported by construction, so they verify the detector fires, not how
often a real model hallucinates. The first row is the one that matters
for trust — grounding never removes an item from a correct cart in this
dataset. The Python and JavaScript implementations are tested against
the same vectors in `eval/grounding_cases.json`.

## Limitations

- Live parsing needs Gemini: your own API key, or the shared demo's
  25-requests-per-day allowance. Transcripts you parse live are sent to
  Gemini; sample orders and reviewed examples stay local.
- The parser only confirms quantities and units the transcript supports.
  Anything ambiguous is left out of the cart and asked about, so a vague
  order produces questions, not a complete cart.
- The reviewed dataset is small and synthetic (117 transcripts), and the
  measured Qwen2.5-0.5B baseline scored 0 exact carts on the 17-example
  holdout — the QLoRA path is an experiment, not the production parser.
- Grounding checks quantities, not item identity: if the model returns
  the wrong item with a quantity the customer did say, grounding keeps
  it. It is also deliberately lenient — a number mentioned for any reason
  (a price, a phone number) can support a quantity — because a false
  flag on a correct cart is worse than a missed hallucination here.
  Quantities the customer implied but never stated ("the usual") become
  questions.
- This builds the cart only: no pricing, inventory, payment, or delivery.

## Run it

The Streamlit app above is the quickest way to try it: reviewed examples
work without a key, and live parsing takes your own Gemini key. The
`web/` desk is the same flow as a static page plus a worker endpoint
(`npm --prefix web run build` bundles it for deployment); it is not
hosted anywhere right now.

<img src="docs/images/kirana-order-desk-mobile.jpg" width="360" alt="Mobile screenshot of the Kirana Order Desk with order metrics and four practice orders">

*Mobile screenshot of the web desk from the first release.*

### Try a correction with live Gemini

In the Streamlit app's **Parse an order** tab, type or dictate
`నాకు 2 kg rice కావాలి. Actually, make it 3 kg.` and parse it. The
expected result is one rice item with a quantity of 3 kg. Then try
deleting the quantities — `rice kavali` — and the cart stays empty with
a clarifying question instead of a guessed amount.
[Get a Gemini API key in Google AI Studio](https://aistudio.google.com/apikey)

Live parsing uses `gemini-3.1-flash-lite` with JSON Schema output and
falls back once to `gemini-3.5-flash-lite` when the default model is
unavailable (any 5xx, a network/timeout error, or a 404 for a retired
model name) or returns empty, truncated, or malformed output. A quota
(429), invalid-key, or safety-block answer is reported as-is, without a
fallback retry.
The web worker also supports a shared demo allowance of 25 requests per
day (resetting at 00:00 UTC) when deployed with a `GEMINI_API_KEY`
secret and the D1 usage table in `drizzle/`; a failed shared call gives
its slot back instead of burning the quota.

The Codespaces badge starts the Streamlit implementation on port 8501. In VS Code, open **Ports → 8501 → Open in Browser**. Streamlit also defaults to `gemini-3.1-flash-lite` and falls back to `gemini-3.5-flash-lite` under the same rules as the web desk. Set `GEMINI_MODEL` to override it (an override is used as-is, without the fallback).

<details>
<summary>Deploy the Streamlit implementation</summary>


1. In your Streamlit workspace, choose **Create app → Yup, I have an app**. [Open Streamlit Community Cloud](https://share.streamlit.io/)
2. Choose **Paste GitHub URL** and paste the app file link. To enter the fields manually, use repository `durgaprasad-mr/voice-to-cart`, branch `main`, and main file path `src/app.py`. [GitHub app file](https://github.com/durgaprasad-mr/voice-to-cart/blob/main/src/app.py)
3. Select **Deploy**. When the app opens, copy its `streamlit.app` URL to share it with reviewers.

Reviewed examples work without a key. For live parsing, viewers can enter their own Gemini key, or you can set `GEMINI_API_KEY` under **Advanced settings → Secrets**. [Streamlit deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

</details>

## Validate the data

```bash
python src/prepare_data.py
python -m eval.benchmark --check-gold
python -m eval.grounding_eval
python -m pytest tests -q
node web/check.mjs
```

The Gemini checks (`tests/test_gemini_parsing.py` and the mocked cases in
`web/check.mjs`) replay scripted Gemini responses — success, malformed
output, quota, invalid key, safety block, and fallback-model recovery —
with no key and no network. They verify the handling around a live call,
not that a real key or model answers; live parsing itself is only
verified by parsing an order with your own key.

The original reviewed CSV has 117 synthetic transcripts and corresponding JSON carts. The preparation script validates both columns, rejects duplicate transcripts, and recreates a 100-example training split and a 17-example holdout using seed 42. Examples with identical reference carts or at least 90% transcript similarity stay in the same split. GitHub Actions runs dataset validation, the benchmark scorer check, and the web checks on pushes and pull requests targeting `main`; run the grounding measurement and Python unit tests locally with the commands above.

The measured Qwen2.5-0.5B-Instruct baseline produced 4 schema-valid outputs and 0 exact carts across the 17 holdout examples. That run used the earlier, shorter prompt; the current prompt adds two worked examples and explicit revision/cancellation rules, and has not been re-measured on the local model. To reproduce that run, install the training dependencies and run `python -m eval.benchmark --base-only --max-new-tokens 256`. [Measured baseline JSON](web/baseline.json)

## Train and benchmark

Use a CUDA-enabled NVIDIA machine for QLoRA training. Use the same prepared splits and base model for training and evaluation.

```bash
python -m pip install -r train/requirements.txt
python src/prepare_data.py
python -m train.finetune_lora
python -m eval.benchmark --adapter models/kirana-qlora --output temp/benchmark.json
```

The adapter fine-tunes Qwen2.5-0.5B-Instruct with 4-bit NF4 weights and computes loss on the assistant response. The benchmark runs the base model and adapter with the same prompts and greedy decoding. It reports schema validity, item precision, recall and F1, exact cart and item match, and whether clarification was needed. Item scoring ignores order and normalizes common unit spellings and mass or volume conversions. Exact cart match also requires matching question text after case and whitespace normalization.

To benchmark on GitHub Actions, publish the trained adapter to a public Hugging Face model repository. Open **Actions → Validate Dataset & Schema → Run workflow** and enter its `owner/repo` ID. The workflow uploads the two-model benchmark as an artifact. Its default model must match the adapter’s base model. The validation set is small and synthetic, so results measure performance on these examples.

## Project files

| Path | Purpose |
| --- | --- |
| `data/raw_synthetic.csv` | Reviewed Telugu–English order examples |
| `src/schema.py` | Pydantic cart schema and shared parser instructions |
| `src/grounding.py` | Quantity grounding, unit canonicalisation, JSON recovery |
| `tests/` | Schema, grounding, scorer, and mocked Gemini parsing tests |
| `eval/grounding_eval.py` | Offline grounding measurement on the reviewed data |
| `src/prepare_data.py` | Dataset validation and deterministic JSONL generation |
| `src/app.py` | Streamlit demo for reviewed examples and live parsing |
| `src/gemini.py` | Gemini request/response handling and fallback, mocked in tests |
| `web/` | Public reviewer desk, order replay tests, and Gemini endpoint |
| `train/finetune_lora.py` | CUDA QLoRA training |
| `eval/benchmark.py` | Held-out base versus adapter evaluation |
| `.github/workflows/ci.yml` | Automatic validation and optional model benchmark |

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for the checks to run and where new
samples and dataset rows belong. Released under the [MIT License](LICENSE).
