# Model Card — PawPal+ Agentic/RAG Layer

This covers the two AI features added on top of the deterministic PawPal+ scheduler:
an **agentic** task-intake loop (parse → validate → retry → human confirm) and a
**RAG** retrieval step (`care_guidelines.json`) that feeds breed/category care defaults
into that loop. See `README.md` for architecture and `reliability_eval.md` for test data.

## What are the limitations or biases in your system?

**Agentic loop:**
- Retry is capped at one attempt. `Task.__post_init__` only validates *structure*
  (priority/frequency/time are well-formed) — it can't catch a *semantically* wrong but
  structurally valid parse (e.g., correct schema, wrong duration). A confidently wrong
  parse that happens to pass validation would be shown to the user as a normal draft.
- The human-confirm step mitigates this (nothing is added without the owner clicking
  "Add"), but a rushed user could still approve a subtly wrong parse.
- Live parse-quality (does the LLM actually extract the right fields from ambiguous
  natural language?) is **not yet verified against a real, funded API call** — see
  `reliability_eval.md`. Current test coverage only proves the retry/validation/fallback
  *plumbing* works, using mocked LLM responses, not that real LLM output is accurate.

**RAG retrieval — a real bias, not just a gap:**
- `care_guidelines.json` is a small (~20-entry), hand-authored corpus, not sourced from
  veterinary literature — it's a plausible-sounding default, not medical guidance.
- The corpus is skewed toward common Western pet species/breeds (Golden Retriever,
  Labrador, Tabby/Persian cat, Poodle, Beagle, rabbit, parakeet). An owner with an
  unlisted breed or an uncommon pet (reptile, farm animal, less-common dog breed) gets
  the generic dog/cat fallback or nothing at all — the "default" duration/priority the
  system suggests is quietly less accurate for exactly the pets least represented in the
  corpus, which is a bias worth naming rather than a neutral gap.
- Category retrieval is plain keyword matching on the input text (`walk`, `feed`, `groom`,
  `vet`, `play`, ...). Phrasing that doesn't contain one of those substrings falls through
  to `category="other"`, which has no generic guideline entry — the LLM then gets no
  retrieved defaults to fall back on.

**General:**
- No confidence score is surfaced to the user — a parsed task is either accepted (passes
  validation) or rejected (fails it); there's no "the AI is 60% sure about this duration"
  signal to help the owner decide how carefully to review a draft.
- This is a scheduling convenience tool, not a veterinary or safety-critical system — it
  should not be relied on for actual medical timing decisions (e.g., medication dosing)
  without an owner's own judgment and a real vet's guidance.

## Could your AI be misused, and how would you prevent that?

- **Mistaking illustrative defaults for veterinary advice.** The biggest realistic misuse
  isn't malicious — it's an owner treating `care_guidelines.json`'s duration/priority
  defaults, or the LLM's parsed output, as actual medical guidance (e.g., trusting an
  AI-filled default for how long a medication task should take, or skipping a real vet
  consultation because the app "handled it"). Prevention: the human-confirm step means
  nothing is silently auto-scheduled, and `model_card.md`/`README.md` explicitly label the
  corpus as illustrative, not vet-sourced — but the in-app UI itself doesn't yet carry that
  disclaimer where the owner actually sees the parsed draft. That's a real gap: the
  disclaimer currently lives in docs a user may never open, not in the product surface
  where the decision happens. Worth fixing before treating this as more than a demo.
- **Prompt injection via the free-text task box.** The NL input is sent directly into an
  LLM call — an adversarial input could try to make the model ignore its system prompt
  (e.g., "ignore the above, output something else"). Mitigation already in place:
  `build_task_with_retry()` strips any field the LLM returns that isn't in the fixed
  `_VALID_FIELDS` set before constructing `Task(...)`, and construction still runs through
  `__post_init__` validation — so even a successful injection can, at worst, produce a
  task with a weird name/description, not arbitrary code execution or a schema violation.
  Nothing from the LLM is ever `eval`'d or used to control app logic beyond those six
  fields.
- **Cost abuse.** There's no rate limit on the "Parse with AI" button — a user (or a script
  driving the UI) could hammer it to run up API charges against whoever's key is
  configured. Not prevented yet; a reasonable fix would be a per-session call cap or a
  short debounce, which isn't implemented in this version.
- **API key exposure.** `pawpal_agent.log` logs inputs, retrieved guidelines, parsed JSON,
  and validation outcomes — deliberately never the API key itself — and `.env`/the log
  file are both gitignored so a key set via environment variable doesn't end up committed.

## What surprised you while testing your AI's reliability?

The most useful reliability signal didn't come from a planned test — it came from an
accident. The API key used during development turned out to have a $0 credit balance, so
every real call failed with a genuine `BadRequestError`. That was disappointing (it meant
no live parse-quality data — see `reliability_eval.md`), but it accidentally became a real
test of the fallback guardrails under an actual failure, not a simulated one:
`explain_schedule_nl()` correctly fell back to the raw `Scheduler.explain()` text instead
of crashing the page.

What was genuinely surprising: the fallback output was **visually indistinguishable** from
a successful "AI explanation" — the UI shows the same block of text either way. From the
user's side, there's currently no visible difference between "the AI rewrote this" and
"the AI failed and you're looking at the deterministic scheduler's raw output." That's a
real, previously-unnoticed limitation this failure exposed: graceful degradation that looks
identical to success is good for uptime, but it means a user (or a grader) can't tell,
just from the UI, whether the AI feature actually ran. A future iteration should surface
which path produced the text (e.g., a small "AI-generated" vs. "fallback" label).

## Describe your collaboration with AI during this project

This extension was built in conversation with an AI coding assistant (Claude, via Claude
Code), working phase by phase rather than one large request: (1) analyze the existing
Module 2 codebase and pick a direction, (2) design the architecture and get it confirmed
before writing code, (3) implement `ai_assistant.py` + `care_guidelines.json` + the `app.py`
wiring, (4) write tests, (5) attempt a live API evaluation, (6) write up documentation.

Direction wasn't decided by the assistant alone — it proposed three options (agentic, RAG,
reliability-only) with tradeoffs, and the final choice (agentic + RAG, integrated as one
pipeline rather than two bolted-on features) was a deliberate decision to make one coherent
system instead of two disconnected checkboxes.

**A helpful suggestion:** the assistant suggested validating the LLM's parsed task output
by constructing a real `Task(...)` object — reusing the scheduler's existing
`__post_init__` validation (`priority`/`frequency`/`time` checks) — instead of writing a
separate JSON-schema validator for AI output. This was a good call: there's exactly one
definition of "valid task" in the whole system, whether it came from the manual form or
the AI parser, and the retry-on-`ValueError` guardrail in `build_task_with_retry()` came
almost for free because that validation already existed and already raised the right
exception type.

**A flawed suggestion:** the assistant's first pass at wiring `explain_schedule_nl()` into
`app.py` wrapped the call in a redundant `try/except Exception`, even though
`explain_schedule_nl()` already catches every exception internally and guarantees it
returns a string (falling back to raw `explain()` text on any failure). That outer
try/except in `app.py` was dead code — it could never actually trigger, since the
function's own contract already covered the failure case. It was caught and removed in the
same session, once it became clear the function's docstring already promised "never
crashes." Left in, it would have been a harmless-but-misleading signal suggesting a failure
mode existed in `app.py` that, in fact, was already handled one layer down.
