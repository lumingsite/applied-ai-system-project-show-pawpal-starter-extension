# PawPal+ (Applied AI System Project)

## Original Project

This extends **PawPal+**, my Module 2 Show project: a Streamlit app that helps a busy pet
owner plan daily pet-care tasks. The original version was fully rule-based — no AI involved.
It let an owner enter pet/task info (duration, priority, recurrence, fixed time) and generated
a daily schedule by packing tasks into the owner's available minutes in priority order, flagging
time conflicts between fixed-time tasks and auto-spawning the next occurrence of recurring
tasks (daily/weekly) when completed.

## Title and Summary

**PawPal+** now layers an **agentic, retrieval-augmented (RAG) assistant** on top of that
deterministic scheduler. An owner can type a task in plain English ("give Mochi her flea
medication every week, takes about 5 minutes") instead of filling out a structured form; an
LLM parses it into a task, filling in missing details (duration, priority) using a small
retrieved breed-care knowledge base, and the deterministic scheduler still does all the actual
packing/conflict/recurrence logic — the AI never invents the schedule itself, only the task
intake and a friendlier explanation of the result. This matters because natural language input
is a lower-friction way for a busy pet owner to log a task than a multi-field form, without
giving up the predictability of a rule-based scheduler underneath.

## Architecture Overview

Two diagrams live in `diagrams/`:

- **`uml_final.mmd`** — class diagram of the deterministic core (`Task`, `Pet`, `Owner`,
  `Scheduler`), unchanged from the original Module 2 project.
- **`ai_agent_architecture.mmd`** — flowchart of the new AI layer:

  1. **Retrieval (RAG)** — `retrieve_guideline(breed, category)` looks up a small hand-curated
     corpus (`care_guidelines.json`) for breed/category care defaults (recommended duration,
     priority). Category is guessed from the input text via cheap keyword matching before
     retrieval runs.
  2. **Agent (LLM)** — `parse_task_from_text()` sends the owner's free-text input plus the
     retrieved guideline to an LLM (Claude), which returns structured task fields as JSON.
  3. **Guardrail / validation** — the parsed fields are used to construct a real `Task(...)`,
     which re-uses the existing `__post_init__` validation (priority/frequency/time checks) as
     the guardrail. On a `ValueError`, `build_task_with_retry()` retries once with the error
     fed back to the LLM; if it still fails, a clean error is returned instead of crashing.
  4. **Human-in-the-loop** — the parsed task is shown back to the owner in the UI for an
     explicit Add/Discard decision before it touches real state.
  5. **Deterministic core** — unchanged `Scheduler` logic (sort, conflict detection, packing).
  6. **Agent (LLM) — output stage** — `explain_schedule_nl()` rewrites the scheduler's raw
     explanation in plain language, grounded in the actual schedule data; falls back to the
     raw text if the LLM call fails for any reason.
  7. **Logging** — every stage (input, retrieved chunk, parsed JSON, validation result,
     retries, final output) is logged to `pawpal_agent.log`.

### Core scheduler features (unchanged from Module 2)

| Feature | Method(s) | Notes |
|---------|-----------|-------|
| Priority-based scheduling | `Scheduler.sort_by_priority()`, `generate_schedule()` | Packs today's plan high→medium→low priority within available minutes. |
| Sorting by time | `Scheduler.sort_by_time()` | Chronological order by `"HH:MM"`; unscheduled tasks sort last. |
| Conflict warnings | `Scheduler.detect_conflicts()` | Flags overlapping fixed-time tasks, even across different pets. O(n log n) interval sweep. |
| Daily/weekly recurrence | `Task.next_occurrence()`, `Pet.complete_task()` | Completing a recurring task auto-spawns its next occurrence; one-off tasks don't respawn. |
| Filtering | `Scheduler.filter_tasks()` | Narrow tasks by pet and/or completion status, independently or combined. |
| Skip explanations | `Scheduler.filter_by_time()` | Tasks that don't fit today are skipped with a specific reason ("exceeds total available time" vs. "not enough remaining time"). |

**Design note:** `Owner.pets` is a `dict[str, Pet]` keyed by name for O(1) add/remove/lookup.
`Pet.tasks` stays a `list[Task]` on purpose — recurring tasks intentionally produce duplicate
names (a completed task and its freshly spawned next occurrence share a name), so a dict keyed
by name would silently drop one.

## Setup Instructions

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export ANTHROPIC_API_KEY=sk-ant-...   # required only for the AI task-parsing / explanation features
streamlit run app.py
```

The manual structured-form task entry works with **no API key at all** — the AI features
(NL task parsing, NL schedule explanation) are additive and degrade gracefully without a key
(see Design Decisions).

Run tests:

```bash
python -m pytest          # all tests, including the mocked-LLM AI pipeline tests
python -m pytest --cov
```

## Reproducible Execution Evidence

Real terminal output, captured directly from this repo (not screenshots, not invented) —
anyone cloning the repo and running the same commands should see the same results.

**`python -m pytest -v`** — full suite, deterministic scheduler tests + mocked-LLM AI tests:

```
============================= test session starts ==============================
platform darwin -- Python 3.13.13, pytest-9.1.1, pluggy-1.6.0
rootdir: /Users/yingfei/codepath/ai 110/applied-ai-system-project-show-pawpal-starter-extension
plugins: anyio-4.14.1
collecting ... collected 12 items

tests/test_ai_assistant.py::test_guess_category_matches_keywords PASSED  [  8%]
tests/test_ai_assistant.py::test_retrieve_guideline_exact_breed_match PASSED [ 16%]
tests/test_ai_assistant.py::test_retrieve_guideline_falls_back_to_generic PASSED [ 25%]
tests/test_ai_assistant.py::test_retrieve_guideline_returns_none_when_no_match_at_all PASSED [ 33%]
tests/test_ai_assistant.py::test_build_task_with_retry_succeeds_on_first_valid_response PASSED [ 41%]
tests/test_ai_assistant.py::test_build_task_with_retry_recovers_after_one_invalid_response PASSED [ 50%]
tests/test_ai_assistant.py::test_build_task_with_retry_gives_up_after_max_retries PASSED [ 58%]
tests/test_pawpal.py::test_mark_complete_changes_status PASSED           [ 66%]
tests/test_pawpal.py::test_add_task_increases_count PASSED               [ 75%]
tests/test_pawpal.py::test_sort_by_time_returns_chronological_order PASSED [ 83%]
tests/test_pawpal.py::test_complete_daily_task_creates_next_day_task PASSED [ 91%]
tests/test_pawpal.py::test_detect_conflicts_flags_duplicate_times PASSED [100%]

============================== 12 passed in 0.07s ===============================
```

**`python main.py`** — deterministic core, no AI involved (input: the hardcoded scenario in `main.py`):

```
Daily plan for Alex:
  00:00 — [Biscuit] Morning Walk (30 min) [priority: high]
  00:30 — [Biscuit] Feeding (10 min) [priority: high]
  00:40 — [Mochi] Playtime (15 min) [priority: medium]

Skipped tasks:
  - [Mochi] Vet Checkup: exceeds total available time
  - [Biscuit] Grooming: not enough remaining time

--- Conflict check ---
  ⚠ Conflict: [Biscuit] Morning Walk (07:00) overlaps [Biscuit] Brushing (07:15)

--- After completing Morning Walk ---
Auto-spawned recurrence: Morning Walk due 2026-08-04 (frequency=daily)
Vet Checkup respawned? False  (expected: False, frequency='once')

--- Filter: only Biscuit's tasks ---
  [Biscuit] Grooming (done=False)
  [Biscuit] Morning Walk (done=True)
  [Biscuit] Feeding (done=False)
  [Biscuit] Brushing (done=False)
  [Biscuit] Morning Walk (done=False)
```

**Reliability/guardrail result — real live API call, not mocked.** The `ANTHROPIC_API_KEY`
available during development had a $0 credit balance, so this call to `explain_schedule_nl()`
hit a genuine `anthropic.BadRequestError`. Pasted below is the actual pass/fail: the function
is supposed to catch any failure and fall back to `Scheduler.explain()`'s raw text rather than
crash — this is that guarantee being exercised for real, not simulated in a test:

```
RAW explain():
Daily plan for Alex:
  00:00 — [Biscuit] Morning Walk (30 min) [priority: high]
  00:30 — [Biscuit] Feeding (10 min) [priority: high]

Skipped tasks:
  - [Mochi] Vet Checkup: exceeds total available time

NL explain() (real BadRequestError raised internally, caught, fell back):
Daily plan for Alex:
  00:00 — [Biscuit] Morning Walk (30 min) [priority: high]
  00:30 — [Biscuit] Feeding (10 min) [priority: high]

Skipped tasks:
  - [Mochi] Vet Checkup: exceeds total available time
```

Result: **Pass** — output is identical to the raw explanation (no crash, no broken page),
confirming the fallback guardrail works under a real failure. Full breakdown of all 12
automated tests plus this live data point: [`reliability_eval.md`](reliability_eval.md).

## Sample Interactions

> **Note:** these are illustrative expected interactions based on the system prompt design
> and haven't been captured from a live, credited API call yet (the API key used during
> development had $0 balance — see `reliability_eval.md`). They'll be replaced with real
> captured output once a funded key is available; until then, treat these as "expected
> behavior," not "verified output."

| Input | Expected AI Output |
|-------|---------------------|
| `"give Mochi her flea medication every week, takes about 5 minutes"` | Parsed task: name="Flea medication", category="health", duration_min=5, priority≈medium (from retrieved Tabby Cat health guideline if unspecified), frequency="weekly" |
| `"walk Biscuit every morning at 7am"` (no duration given) | Parsed task: name="Morning Walk", category="walk", duration_min=45 (filled from the Golden Retriever walk guideline in `care_guidelines.json`), time="07:00", frequency="daily" |
| `"one-time vet checkup for Mochi tomorrow at 2:30pm, about an hour and a half"` | Parsed task: name="Vet Checkup", category="health", duration_min=90, time="14:30", frequency="once" |

Real captured output — this one **is** verified, from an actual (failing) live API call made
during development: a $0-credit key caused a genuine `BadRequestError`, and `explain_schedule_nl()`
correctly fell back to the raw explanation instead of crashing:

```
RAW explain():
Daily plan for Alex:
  00:00 — [Biscuit] Morning Walk (30 min) [priority: high]
  00:30 — [Biscuit] Feeding (10 min) [priority: high]

Skipped tasks:
  - [Mochi] Vet Checkup: exceeds total available time

NL explain() (after real API failure, fallback triggered):
Daily plan for Alex:
  00:00 — [Biscuit] Morning Walk (30 min) [priority: high]
  00:30 — [Biscuit] Feeding (10 min) [priority: high]

Skipped tasks:
  - [Mochi] Vet Checkup: exceeds total available time
```

### Core scheduler sample output (deterministic, no AI — `python main.py`)

`main.py` exercises the rule-based backend directly: two pets, priority scheduling, sorting,
a deliberate time conflict, recurrence, and filtering.

```
Daily plan for Alex:
  00:00 — [Biscuit] Morning Walk (30 min) [priority: high]
  00:30 — [Biscuit] Feeding (10 min) [priority: high]
  00:40 — [Mochi] Playtime (15 min) [priority: medium]

Skipped tasks:
  - [Mochi] Vet Checkup: exceeds total available time
  - [Biscuit] Grooming: not enough remaining time

--- Conflict check ---
  ⚠ Conflict: [Biscuit] Morning Walk (07:00) overlaps [Biscuit] Brushing (07:15)

--- After completing Morning Walk ---
Auto-spawned recurrence: Morning Walk due 2026-07-06 (frequency=daily)
Vet Checkup respawned? False  (expected: False, frequency='once')
```

### Streamlit UI walkthrough

1. **Set Up Profile** — enter owner name, daily available minutes, pet name/breed/age.
2. **Add Tasks** — structured form (name, duration, priority, category, repeat, optional fixed
   time), *or* the new "describe a task in plain English" box wired to the AI pipeline above.
3. **Generate Schedule** — shows conflict warnings, the sorted plan, skipped tasks with
   reasons, and the AI's plain-language explanation of the result.

## Design Decisions

- **Retrieval is keyword matching over a small JSON file, not embeddings.** At ~20 corpus
  entries, a vector DB would be pure overhead. Category is guessed from the input text with a
  keyword lookup (`walk`, `feed`, `groom`, `vet`, ...) purely to pick which guideline chunk to
  retrieve — it's not the thing being tested for accuracy, the LLM parse is.
- **Validation reuses `Task.__post_init__` instead of a separate LLM-output schema.** The
  scheduler already raises `ValueError` on bad priority/frequency/time; wiring the agent's
  guardrail through that same code path means there's exactly one source of truth for what a
  valid task looks like, whether it came from the manual form or the AI.
  It also means the retry loop for a change in validation rules doesn't need be touched.
- **Retry is capped at one attempt, not looped indefinitely.** An LLM that can't produce valid
  JSON twice in a row is unlikely to succeed on a third try with the same feedback; capping it
  keeps the UI responsive and avoids silently burning API calls on a bad input.
- **Human confirms the parsed task before it's added.** The AI's job is intake, not the final
  word — an owner can see exactly what got parsed (including any guideline-filled defaults)
  and reject it before it touches `pet.tasks`.
- **`explain_schedule_nl()` always falls back to raw `explain()` on any failure**, so a network
  hiccup or an unfunded API key degrades to "still shows the schedule," never a broken page —
  confirmed for real during development (see Sample Interactions above).
- **The `anthropic` import is lazy**, inside `_call_llm()`, not at module load time — so the
  app, the manual form, and the deterministic scheduler tests all work with zero AI
  dependencies installed or configured.
- Original scheduler tradeoffs (strict priority-order packing over knapsack optimization,
  `Owner.pets` as a dict but `Pet.tasks` as a list to allow duplicate names from recurrence)
  are unchanged from the Module 2 project — see `reflection.md`.

## Testing Summary

**12/12 automated tests pass** (`python -m pytest`): 5 original deterministic scheduler tests,
plus 7 new tests for the AI layer (`tests/test_ai_assistant.py`) covering `retrieve_guideline()`,
`guess_category()`, and the full parse→validate→retry pipeline — all with the LLM call mocked
via `monkeypatch`, so they run offline and deterministically with no API key required.

| Test | What it verifies |
|------|-------------------|
| `test_mark_complete_changes_status` | `Task.mark_complete()` flips `is_completed`. |
| `test_add_task_increases_count` | `Pet.add_task()` appends to `Pet.tasks`. |
| `test_sort_by_time_returns_chronological_order` | `Scheduler.sort_by_time()` orders tasks by `"HH:MM"`, unscheduled last. |
| `test_complete_daily_task_creates_next_day_task` | `Pet.complete_task()` marks a `"daily"` task done and auto-spawns its next occurrence. |
| `test_detect_conflicts_flags_duplicate_times` | `Scheduler.detect_conflicts()` flags overlapping fixed-time tasks across *different* pets. |
| `test_build_task_with_retry_succeeds_on_first_valid_response` | Valid LLM JSON on first try → `Task` built correctly, no retry. |
| `test_build_task_with_retry_recovers_after_one_invalid_response` | Invalid first response → retry fires with error fed back → second response valid → task returned. |
| `test_build_task_with_retry_gives_up_after_max_retries` | Both responses invalid → no crash, returns `(None, error_message)`. |
| `test_retrieve_guideline_exact_breed_match` | Known breed+category → correct guideline returned. |
| `test_retrieve_guideline_falls_back_to_generic` | Unknown breed → falls back to `generic` entry. |
| `test_retrieve_guideline_returns_none_when_no_match_at_all` | No match at all → returns `None` gracefully. |
| `test_guess_category_matches_keywords` | Sample phrases classified to the expected category. |

What worked: separating "does the pipeline handle a bad LLM response correctly" (testable
offline, deterministic) from "does the LLM parse language accurately" (needs a real, funded
API call) meant the guardrail/retry logic could be fully verified without ever touching a live
API key in the test suite.

What didn't (yet): a live parse-quality evaluation — judging real LLM output against
correctness criteria — is still pending, because the API key available during development had
no credits. One unplanned but genuine live data point did land: a real `BadRequestError` from
the unfunded key confirmed the `explain_schedule_nl()` fallback guardrail actually works under
a real failure, not just a simulated one in a mocked test.

What I learned: designing the validation step to reuse the existing `Task.__post_init__`
rules — rather than inventing a parallel "is this AI output OK?" check — meant the guardrail
was trustworthy from day one, since it's the same code path the deterministic form already
relies on. Full details and the live/mocked test breakdown: [`reliability_eval.md`](reliability_eval.md).

---

*This project's responsible-AI reflection — AI collaboration process, a helpful vs. a flawed
AI suggestion, and system limitations — is documented separately in `model_card.md`.*

## Portfolio

**Code:** https://github.com/lumingsite/applied-ai-system-project-show-pawpal-starter-extension

**What this project says about me as an AI engineer:** I don't treat "the AI feature works" as
the finish line — I treat "I can prove it works, and I know exactly how it fails" as the
finish line. When a live API call failed during testing because of a $0-credit key, I didn't
paper over the gap with invented sample output; I documented the real failure, used it as
genuine reliability evidence, and left the untested parts clearly marked as pending rather than
faking confidence I didn't have. I also design guardrails by reusing what already exists and is
already trusted (routing AI-parsed output through the scheduler's own `Task` validation) instead
of bolting on a parallel, unproven safety layer — and I hold AI-assisted code to that same bar,
catching and removing a redundant, dead-code try/except during review instead of leaving
harmless-looking cruft in place. That combination — build fast with an AI assistant, but verify
everything it produces and refuse to overstate what's actually been proven — is how I want to
work as this gets applied to systems with real consequences, not just a class project.
