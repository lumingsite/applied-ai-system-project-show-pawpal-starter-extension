# Reliability & Evaluation — PawPal+ Agentic/RAG Layer

Two kinds of evidence below: **automated tests** (deterministic, mocked LLM — verify the
guardrail/retry/retrieval logic itself) and **one real live-API data point** (an actual
Anthropic API failure that occurred while preparing this eval, which happened to exercise
both fallback guardrails for real). Full live parse-quality evaluation (judging real LLM
output against criteria) is not yet done — noted at the bottom with what's needed to run it.

## Summary

12/12 automated tests pass (`python -m pytest`): 5 original `Scheduler`/`Task` tests, plus
7 new tests covering `retrieve_guideline()`, `guess_category()`, and the parse→validate→retry
pipeline in `ai_assistant.py` (LLM calls mocked via `monkeypatch` so these run offline,
deterministically, with no API key). Separately, a real live API call — made with a key that
turned out to have a $0 credit balance — triggered a genuine `BadRequestError`. That real
failure confirmed both fallback guardrails fire correctly under actual failure conditions
(see live section below), not just in mocked tests.

## Automated tests (mocked LLM, deterministic)

| Test | Evaluation Criteria | Result |
|------|----------------------|--------|
| `test_build_task_with_retry_succeeds_on_first_valid_response` | Valid LLM JSON on first try → `Task` built correctly, no retry | Pass |
| `test_build_task_with_retry_recovers_after_one_invalid_response` | First LLM response has invalid `frequency="monthly"` → `Task(**fields)` raises → retry fires, error fed back, second response valid → task returned, exactly 2 calls made | Pass |
| `test_build_task_with_retry_gives_up_after_max_retries` | Both LLM responses invalid (`priority="urgent"`) → no crash, returns `(None, error_message)` after `max_retries+1` attempts | Pass |
| `test_retrieve_guideline_exact_breed_match` | `("Golden Retriever", "walk")` → returns correct guideline (priority=high, duration=45) | Pass |
| `test_retrieve_guideline_falls_back_to_generic` | Unknown breed + known category → falls back to `generic` entry instead of `None` | Pass |
| `test_retrieve_guideline_returns_none_when_no_match_at_all` | Unknown breed + unmatched category → returns `None` gracefully, no exception | Pass |
| `test_guess_category_matches_keywords` | 5 sample phrases (walk/feeding/grooming/health/unrelated) → each classified to expected category or `"other"` | Pass |

Run yourself: `python -m pytest tests/test_ai_assistant.py -v`

## Live API data point (unplanned, but real)

While setting up a live eval, the API key in use had a $0 credit balance, so every call
returned a real `anthropic.BadRequestError` (`"Your credit balance is too low..."`). This
still produced useful reliability evidence, since it's a genuine failure the app must survive:

| Real Input | Evaluation Criteria | Result |
|------------|----------------------|--------|
| `explain_schedule_nl(scheduler)` called against a real `BadRequestError` | Must not crash or show a broken page — degrade to `Scheduler.explain()`'s raw text | **Pass** — caught by its own `except Exception`, returned raw explanation text unchanged |
| `build_task_with_retry(...)` called against the same real `BadRequestError` | `build_task_with_retry()` itself only catches `ValueError`/`TypeError` (validation errors), not API errors — so the guardrail lives in `app.py`'s `try/except` around the call | **Pass** — `app.py` caught it and would show `"AI request failed: ..."` instead of crashing the page |

## Not yet done: live parse-quality eval

The tests above verify the *pipeline's* behavior (retry logic, fallback, retrieval correctness)
using mocked or failing LLM calls — they don't yet judge whether a real, successful LLM call
parses natural language *accurately*. That needs a funded API key. Planned test set, ready to
run and fill in once credits are available (`python` script used for this is disposable, not
committed — just re-run `parse_task_from_text`/`build_task_with_retry` per row and judge):

| Test Input | Evaluation Criteria | Result |
|------------|----------------------|--------|
| "give Mochi her flea medication every week, takes about 5 minutes" | duration=5, frequency=weekly, category≈health | TODO |
| "walk Biscuit every morning at 7am" (no duration stated) | duration filled from RAG guideline (~45 min for Golden Retriever), time=07:00, frequency=daily | TODO |
| "one-time vet checkup for Mochi tomorrow at 2:30pm, about an hour and a half" | frequency=once, duration=90, time=14:30 | TODO |
| "" (empty input) | Handled gracefully — clean error, not a crash | TODO |
| "do something nice for the cat" (vague) | Still produces a valid `Task` or a clean error, never crashes | TODO |
| "brush Biscuit every month" (unsupported frequency) | System doesn't support "monthly" — check it maps to the closest valid value or errors cleanly rather than producing a silently-wrong schedule | TODO |
| "asdkjhasdkjh 123 !!!" (gibberish) | Handled gracefully, no crash | TODO |

**Note on the exposed key:** the API key used to attempt this live eval was pasted directly in
chat and should be treated as compromised — revoke it at console.anthropic.com and generate a
fresh one before funding it or using it for real development.
