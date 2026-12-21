# Contributing

Thanks for helping improve the Kirana Order Desk. Small, focused changes are
easiest to review.

## Run the checks first

```bash
python -m pip install "pydantic>=2.10,<3"
python src/prepare_data.py
python -m eval.benchmark --check-gold
python -m eval.grounding_eval
python -m pytest tests -q
node web/check.mjs
```

All of these must pass before and after your change. They are the same checks
GitHub Actions runs on pushes and pull requests to `main`. The web checks
also run with `npm --prefix web run check`, and `npm --prefix web run build`
bundles the reviewer desk into `dist/server/`.

## Try the app

- Streamlit: `python -m pip install -r requirements.txt`, then
  `python -m streamlit run src/app.py`. Reviewed examples work without a
  key; live parsing needs a Gemini API key.
- Web desk: it is not hosted right now; read `web/` — `orders.js` holds
  the sample replays, cart validation, and the JavaScript mirror of the
  grounding rules, `worker.mjs` the Gemini endpoint and shared-demo
  daily limit.

## Guidelines

- Keep the cart contract in one place: `src/schema.py` for Python and
  `web/orders.js` for the web desk must agree on item shape, duplicate
  handling, and clarification questions. The grounding rules in
  `src/grounding.py` and `web/orders.js` must also agree — add a vector
  to `eval/grounding_cases.json` when you change them, and keep the
  prompt in `src/schema.py` and `web/worker.mjs` in sync.
- New sample orders belong in `web/orders.js` with replay actions, plus an
  assertion in `web/check.mjs`. New dataset rows go in
  `data/raw_synthetic.csv` and must pass `src/prepare_data.py` (no duplicate
  transcripts; near-duplicates stay in the same split).
- Never commit a real Gemini API key. Use your own key in the UI, the
  `GEMINI_API_KEY` environment variable locally, or a Site/Streamlit secret
  when deploying.
- Describe what you changed and which checks you ran in the pull request.
