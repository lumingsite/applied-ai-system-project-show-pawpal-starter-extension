import ai_assistant
from pawpal_system import Pet


def test_guess_category_matches_keywords():
    assert ai_assistant.guess_category("take the dog for a walk") == "walk"
    assert ai_assistant.guess_category("give her breakfast") == "feeding"
    assert ai_assistant.guess_category("brush his coat") == "grooming"
    assert ai_assistant.guess_category("annual vet checkup") == "health"
    assert ai_assistant.guess_category("something unrelated entirely") == "other"


def test_retrieve_guideline_exact_breed_match():
    guideline = ai_assistant.retrieve_guideline("Golden Retriever", "walk")
    assert guideline is not None
    assert guideline["recommended_priority"] == "high"
    assert guideline["recommended_duration_min"] == 45


def test_retrieve_guideline_falls_back_to_generic():
    guideline = ai_assistant.retrieve_guideline("Some Made Up Breed", "feeding")
    assert guideline is not None
    assert guideline["breed"] == "generic"


def test_retrieve_guideline_returns_none_when_no_match_at_all():
    assert ai_assistant.retrieve_guideline("Some Made Up Breed", "other") is None


def test_build_task_with_retry_succeeds_on_first_valid_response(monkeypatch):
    monkeypatch.setattr(
        ai_assistant,
        "_call_llm",
        lambda system, user: (
            '{"name": "Flea meds", "category": "health", "duration_min": 5, '
            '"priority": "medium", "frequency": "weekly", "time": "", "description": ""}'
        ),
    )
    pet = Pet(name="Mochi", breed="Tabby Cat", age=2)

    task, error = ai_assistant.build_task_with_retry("give Mochi flea meds weekly", pet)

    assert error is None
    assert task.name == "Flea meds"
    assert task.frequency == "weekly"
    assert task.priority == "medium"


def test_build_task_with_retry_recovers_after_one_invalid_response(monkeypatch):
    responses = [
        # invalid: "monthly" isn't an allowed frequency, so Task(**fields) raises ValueError
        '{"name": "Grooming", "category": "grooming", "duration_min": 20, '
        '"priority": "low", "frequency": "monthly", "time": "", "description": ""}',
        '{"name": "Grooming", "category": "grooming", "duration_min": 20, '
        '"priority": "low", "frequency": "weekly", "time": "", "description": ""}',
    ]
    calls = []

    def fake_call_llm(system, user):
        calls.append(user)
        return responses[len(calls) - 1]

    monkeypatch.setattr(ai_assistant, "_call_llm", fake_call_llm)
    pet = Pet(name="Biscuit", breed="Golden Retriever", age=3)

    task, error = ai_assistant.build_task_with_retry("groom Biscuit weekly", pet, max_retries=1)

    assert error is None
    assert task.frequency == "weekly"
    assert len(calls) == 2
    assert "invalid" in calls[1].lower()


def test_build_task_with_retry_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr(
        ai_assistant,
        "_call_llm",
        lambda system, user: (
            '{"name": "Bad", "category": "other", "duration_min": 5, '
            '"priority": "urgent", "frequency": "once", "time": "", "description": ""}'
        ),
    )
    pet = Pet(name="Mochi", breed="Tabby Cat", age=2)

    task, error = ai_assistant.build_task_with_retry("do something", pet, max_retries=1)

    assert task is None
    assert error is not None
    assert "2 attempts" in error
