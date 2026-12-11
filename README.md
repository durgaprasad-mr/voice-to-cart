# Kirana Order Reconciler

[Open the live Kirana Order Desk](https://kirana-order-desk.grassyroot1024.chatgpt.site/)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/durgaprasad-mr/voice-to-cart?quickstart=1)

Reconcile Telugu–English grocery orders into structured carts. The parser applies changes and cancellations and asks clarifying questions when the customer leaves details unresolved.

> **Built for the Scaler × Wispr Flow India Runs on Voice hackathon.**

## Try the app

Open the demo and tap **Next message** twice. In the first sample, sugar leaves the cart, rice changes to 3 kg, and the customer gets a question about coriander. You can download the final cart or pick another sample. Sample orders work without credentials. [Live reviewer demo](https://kirana-order-desk.grassyroot1024.chatgpt.site/)

<img src="docs/images/kirana-order-desk-mobile.jpg" width="360" alt="Mobile screenshot of the Kirana Order Desk with order metrics and four practice orders">

*Mobile screenshot from the first release.*

### Try a correction with live Gemini

1. Open **Use my order**. Type, paste, or dictate `నాకు 2 kg rice కావాలి.` with Wispr Flow.
2. Tap **Add message** and enter `Actually, make it 3 kg.`
3. Tap **Build cart**. The expected result is one rice item with a quantity of 3 kg. Add any delivery instructions in **Delivery note** to keep them separate from the order in the cart and its JSON download.

If the form says the shared Gemini demo is available, leave the API key field blank. The shared demo allows 25 requests per day and resets at 00:00 UTC. If shared access is unavailable, open **Enter a Gemini API key** to use your own key, or switch back to **Try a sample**. [Get a Gemini API key in Google AI Studio](https://aistudio.google.com/apikey)

Live parsing uses `gemini-3.1-flash-lite` with JSON Schema output and falls back to `gemini-3.5-flash-lite` if Gemini returns HTTP 503.

To enable shared access on ChatGPT Sites, save `GEMINI_API_KEY` as a Site secret and publish. The D1 database stores only a date and request count for the shared limit. [Manage Site secrets](https://help.openai.com/en/articles/20001339-creating-and-using-chatgpt-sites)

The Codespaces badge starts the Streamlit implementation on port 8501. In VS Code, open **Ports → 8501 → Open in Browser**. Streamlit also defaults to `gemini-3.1-flash-lite`. Set `GEMINI_MODEL` to override it.

To run locally on Python 3.10 or later:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run src/app.py
```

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
```

The original reviewed CSV has 117 synthetic transcripts and corresponding JSON carts. The preparation script validates both columns, rejects duplicate transcripts, and recreates a 100-example training split and a 17-example holdout using seed 42. Examples with identical reference carts or at least 90% transcript similarity stay in the same split. GitHub Actions runs validation and checks the benchmark scorer on fixture outputs on pushes and pull requests targeting `main`.

The measured Qwen2.5-0.5B-Instruct baseline produced 4 schema-valid outputs and 0 exact carts across the 17 holdout examples. To reproduce that run, install the training dependencies and run `python -m eval.benchmark --base-only --max-new-tokens 256`. [Measured baseline JSON](web/baseline.json)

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
| `src/prepare_data.py` | Dataset validation and deterministic JSONL generation |
| `src/app.py` | Streamlit demo for reviewed examples and live parsing |
| `web/` | Public reviewer desk, order replay tests, and Gemini endpoint |
| `train/finetune_lora.py` | CUDA QLoRA training |
| `eval/benchmark.py` | Held-out base versus adapter evaluation |
| `.github/workflows/ci.yml` | Automatic validation and optional model benchmark |
