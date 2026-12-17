# Contributing to SIFT

Thanks for helping improve scam safety for real people. Please keep changes small, honest and tested.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/`. API docs are at `http://127.0.0.1:8000/docs`.

## Run checks

```bash
python -m pytest -q --cov=app --cov-report=term-missing
```

CI (`.github/workflows/ci.yml`) runs the full suite, coverage and a live `/api/health` smoke check on every push and pull request.

## Rules for data and claims

- Never invent testimonials, customer names, logos, dataset rows or accuracy numbers.
- Model changes must update `docs/MODEL_EVALUATION.md`, `docs/model_evaluation.json`, `README.md`, `how-it-works.html`, `faq.html`, `privacy.html`, `index.html` and `tests/test_api_v1.py` so all numbers stay consistent.
- Keep the rule engine authoritative. A model score must never lower a critical rule verdict.
- Keep the honest privacy wording: messages reach the server for analysis and are not stored. Do not claim “zero transmission” or “zero knowledge”.
- Label any hand-written scenario set as a behavior check, not an accuracy benchmark.

## Code guidelines

- Python 3.11+ with FastAPI, Pydantic and standard-library SQLite.
- Frontend is plain HTML, CSS and JavaScript served by FastAPI. No build step.
- Keep frontend DOM rendering on `textContent`; do not inject API data with `innerHTML`.
- Add tests for new endpoints, validation, rate limits and page content.
- Preserve existing response fields unless you version the API. Breaking API changes go to a new `/api/v2` path.

## Pull request checklist

- [ ] Tests pass locally with coverage.
- [ ] New behavior has tests.
- [ ] Docs and UI claims match measured evidence.
- [ ] No secrets, keys or raw user messages are committed.
- [ ] Mobile layout and keyboard focus still work.

## Reporting bugs

Open an issue at <https://github.com/AlfinTG/SIFT/issues> with steps to reproduce and the expected result. For security issues, follow [docs/SECURITY.md](docs/SECURITY.md) instead of opening a public issue.
