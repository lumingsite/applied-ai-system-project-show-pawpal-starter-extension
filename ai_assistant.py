"""Agentic + RAG layer for PawPal+.

Pipeline: retrieve a breed/category care guideline -> LLM parses free-text
task descriptions into structured Task fields, using the guideline to fill
gaps -> the result is validated through Task's own __post_init__ rules ->
on validation failure, retry once with the error fed back to the LLM ->
a second LLM call turns the deterministic Scheduler's output into a plain
-language explanation, grounded in the actual schedule data.
"""

import json
import logging
import os
from pathlib import Path

from pawpal_system import Task

_GUIDELINES_PATH = Path(__file__).parent / "care_guidelines.json"

_CATEGORY_KEYWORDS = {
    "walk": ("walk", "hike", "outside"),
    "feeding": ("feed", "food", "meal", "breakfast", "lunch", "dinner"),
    "grooming": ("groom", "brush", "bath", "nail", "trim"),
    "health": ("vet", "checkup", "check-up", "medication", "med", "sick", "shot", "vaccine"),
    "enrichment": ("play", "toy", "enrichment", "training"),
}

_VALID_FIELDS = {"name", "category", "duration_min", "description", "priority", "frequency", "time"}

logger = logging.getLogger("pawpal_agent")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    _handler = logging.FileHandler(Path(__file__).parent / "pawpal_agent.log")
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(_handler)


def _load_guidelines() -> list[dict]:
    with open(_GUIDELINES_PATH) as f:
        return json.load(f)


def guess_category(nl_input: str) -> str:
    """Cheap keyword-based category guess, used only to pick which guideline to retrieve."""
    lowered = nl_input.lower()
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return category
    return "other"


def retrieve_guideline(breed: str, category: str) -> dict | None:
    """Look up a care guideline by breed + category, falling back to a generic entry.

    Simple keyword/field match over a small hand-curated corpus (care_guidelines.json) —
    the retrieval half of the RAG pipeline. No embeddings needed at this corpus size.
    """
    guidelines = _load_guidelines()
    breed_lower = (breed or "").strip().lower()

    for entry in guidelines:
        if entry["breed"].lower() == breed_lower and entry["category"] == category:
            return entry
    for entry in guidelines:
        if entry["breed"] == "generic" and entry["category"] == category:
            return entry
    return None


def _call_llm(system: str, user: str) -> str:
    """Single point of contact with the LLM provider — kept separate so tests can monkeypatch it."""
    import anthropic

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    model = os.environ.get("PAWPAL_MODEL", "claude-sonnet-5")
    response = client.messages.create(
        model=model,
        max_tokens=500,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return response.content[0].text


def _extract_json(text: str) -> dict:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.startswith("json"):
            stripped = stripped[4:]
    start, end = stripped.find("{"), stripped.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object found in LLM output: {text!r}")
    return json.loads(stripped[start:end + 1])


_PARSE_SYSTEM_PROMPT = """You turn a pet owner's plain-English task description into structured JSON \
for a pet care scheduler. Respond with ONLY a JSON object, no prose, no markdown fences.

Required JSON keys:
  name (str), category (str), duration_min (int), priority ("high"|"medium"|"low"),
  frequency ("once"|"daily"|"weekly"), time (str, "HH:MM" 24hr or "" if unspecified),
  description (str, "" if none)

If the owner didn't state a duration or priority, use the provided care guideline as a \
default — do not leave them blank and do not invent a time that wasn't mentioned."""


def parse_task_from_text(nl_input: str, pet, error_feedback: str | None = None) -> dict:
    """Run one LLM call to extract Task fields, using a retrieved guideline to fill gaps."""
    category_guess = guess_category(nl_input)
    guideline = retrieve_guideline(pet.breed, category_guess)
    logger.info("retrieved guideline for breed=%r category=%r: %r", pet.breed, category_guess, guideline)

    guideline_text = (
        f"Care guideline for a {pet.breed}, category '{category_guess}': "
        f"recommended duration {guideline['recommended_duration_min']} min, "
        f"recommended priority '{guideline['recommended_priority']}'. {guideline['note']}"
        if guideline else "No specific care guideline found for this breed/category."
    )

    user_prompt = (
        f"Pet: {pet.name}, a {pet.breed}.\n"
        f"Owner's task description: {nl_input!r}\n"
        f"{guideline_text}"
    )
    if error_feedback:
        user_prompt += f"\n\nYour previous JSON was invalid: {error_feedback}\nFix it and try again."

    logger.info("parse_task_from_text input=%r", nl_input)
    raw = _call_llm(_PARSE_SYSTEM_PROMPT, user_prompt)
    fields = _extract_json(raw)
    logger.info("parsed fields=%r", fields)
    return fields


def build_task_with_retry(nl_input: str, pet, max_retries: int = 1) -> tuple[Task | None, str | None]:
    """Parse NL input into a validated Task, retrying once on validation failure.

    Validation is Task's own __post_init__ (priority/frequency/time checks) — the
    guardrail here is reusing rules that already exist, not inventing new ones.
    Returns (task, None) on success or (None, error_message) if both attempts fail.
    """
    error_feedback = None
    for attempt in range(max_retries + 1):
        try:
            fields = parse_task_from_text(nl_input, pet, error_feedback=error_feedback)
            unknown = set(fields) - _VALID_FIELDS
            for key in unknown:
                fields.pop(key)
            task = Task(**fields)
            logger.info("validation succeeded on attempt %d: %r", attempt + 1, task)
            return task, None
        except (ValueError, TypeError) as e:
            logger.warning("validation failed on attempt %d: %s", attempt + 1, e)
            error_feedback = str(e)

    return None, f"Could not turn that into a valid task after {max_retries + 1} attempts: {error_feedback}"


_EXPLAIN_SYSTEM_PROMPT = """You rewrite a pet care schedule in warm, plain language for the pet owner. \
Use ONLY the schedule data given to you — never invent tasks, times, or pets that aren't listed. \
Keep it under 120 words."""


def explain_schedule_nl(scheduler) -> str:
    """Rewrite Scheduler.explain() output in friendlier language, grounded in the real schedule.

    Falls back to the raw explain() text if the LLM call fails for any reason —
    the user always sees a schedule, never a crash.
    """
    raw_explanation = scheduler.explain()
    try:
        logger.info("explain_schedule_nl called")
        friendly = _call_llm(_EXPLAIN_SYSTEM_PROMPT, raw_explanation)
        logger.info("explain_schedule_nl succeeded")
        return friendly
    except Exception as e:
        logger.warning("explain_schedule_nl failed, falling back to raw explain(): %s", e)
        return raw_explanation
