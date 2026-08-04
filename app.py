import streamlit as st
from pawpal_system import Owner, Pet, Task, Scheduler
from ai_assistant import build_task_with_retry, explain_schedule_nl

st.set_page_config(page_title="PawPal+", page_icon="🐾", layout="centered")
st.title("🐾 PawPal+")

# Initialize session state once per session
if "owner" not in st.session_state:
    st.session_state.owner = None

# --- Step 1: Owner + Pet Profile ---
st.subheader("Step 1: Set Up Profile")

with st.form("profile_form"):
    owner_name = st.text_input("Owner name", value="Jordan")
    available_minutes = st.number_input("Time available today (minutes)", min_value=10, max_value=480, value=60)
    pet_name = st.text_input("Pet name", value="Mochi")
    breed = st.text_input("Breed", value="Tabby Cat")
    age = st.number_input("Pet age (years)", min_value=0, max_value=30, value=2)
    special_needs = st.text_input("Special needs (optional)", value="")
    profile_submitted = st.form_submit_button("Save Profile")

if profile_submitted:
    pet = Pet(name=pet_name, breed=breed, age=int(age), special_needs=special_needs)
    owner = Owner(name=owner_name, available_minutes=int(available_minutes))
    owner.add_pet(pet)
    st.session_state.owner = owner
    st.success(f"Profile saved for {owner_name} and {pet_name}!")

# --- Step 2: Add Tasks ---
if st.session_state.owner:
    owner = st.session_state.owner
    pet = next(iter(owner.pets.values()))

    st.divider()
    st.subheader("Step 2: Add Tasks")

    col1, col2, col3 = st.columns(3)
    with col1:
        task_name = st.text_input("Task name", value="Morning walk")
    with col2:
        duration = st.number_input("Duration (minutes)", min_value=1, max_value=240, value=20)
    with col3:
        priority = st.selectbox("Priority", ["high", "medium", "low"])

    col4, col5 = st.columns(2)
    with col4:
        category = st.text_input("Category (e.g. walk, feeding, grooming)", value="walk")
    with col5:
        frequency = st.selectbox("Repeats", ["once", "daily", "weekly"])

    fixed_time = st.text_input("Fixed time, optional (HH:MM, 24hr)", value="")

    if st.button("Add Task"):
        try:
            task = Task(
                name=task_name,
                category=category,
                duration_min=int(duration),
                priority=priority,
                frequency=frequency,
                is_recurring=frequency != "once",
                time=fixed_time,
            )
            pet.add_task(task)
            st.success(f"Added: {task_name}")
        except ValueError as e:
            st.error(str(e))

    st.markdown("**🤖 Or describe a task in plain English**")
    nl_task_input = st.text_input(
        "Task description",
        key="nl_task_input",
        placeholder="e.g. give Mochi her flea medication every week, takes about 5 minutes",
        label_visibility="collapsed",
    )
    if st.button("Parse with AI"):
        if not nl_task_input.strip():
            st.warning("Type a task description first.")
        else:
            try:
                draft_task, error = build_task_with_retry(nl_task_input, pet)
            except Exception as e:
                draft_task, error = None, f"AI request failed: {e}"
            st.session_state.ai_draft_task = draft_task
            st.session_state.ai_draft_error = error

    if st.session_state.get("ai_draft_error"):
        st.error(st.session_state.ai_draft_error)

    if st.session_state.get("ai_draft_task"):
        draft = st.session_state.ai_draft_task
        st.info(
            f"Parsed: **{draft.name}** — {draft.duration_min} min, priority={draft.priority}, "
            f"repeats={draft.frequency}, time={draft.time or 'unscheduled'}"
        )
        col_confirm, col_reject = st.columns(2)
        with col_confirm:
            if st.button("✅ Add this task"):
                pet.add_task(draft)
                st.session_state.ai_draft_task = None
                st.success(f"Added: {draft.name}")
                st.rerun()
        with col_reject:
            if st.button("❌ Discard"):
                st.session_state.ai_draft_task = None
                st.rerun()

    if pet.tasks:
        st.write(f"Tasks for {pet.name}:")
        st.table([
            {
                "Task": t.name,
                "Category": t.category,
                "Duration (min)": t.duration_min,
                "Priority": t.priority,
                "Time": t.time or "—",
                "Repeats": t.frequency,
                "Done": t.is_completed,
            }
            for t in pet.tasks
        ])
    else:
        st.info("No tasks yet. Add one above.")

    # --- Step 3: Generate Schedule ---
    st.divider()
    st.subheader("Step 3: Generate Schedule")

    if st.button("Generate Schedule"):
        if not pet.get_pending_tasks():
            st.warning("No pending tasks to schedule. Add tasks above.")
        else:
            scheduler = Scheduler(owner)

            conflicts = scheduler.detect_conflicts()
            if conflicts:
                st.markdown("**⚠️ Schedule Conflicts**")
                for warning in conflicts:
                    st.warning(warning)
            else:
                st.success("No conflicts — all fixed-time tasks fit ✅")

            plan = scheduler.generate_schedule()
            if plan:
                st.markdown("**📅 Today's Plan** (sorted by priority)")
                st.table([
                    {
                        "Time": f"{item['start_min'] // 60:02d}:{item['start_min'] % 60:02d}",
                        "Pet": item["pet"].name,
                        "Task": item["task"].name,
                        "Duration (min)": item["task"].duration_min,
                        "Priority": item["task"].priority,
                    }
                    for item in plan
                ])

            _, skipped = scheduler.filter_by_time(scheduler.sort_by_priority())
            if skipped:
                st.markdown("**⏭️ Skipped Tasks**")
                for pet_, task_, reason in skipped:
                    st.warning(f"[{pet_.name}] {task_.name}: {reason}")

            st.markdown("**💬 AI Explanation**")
            st.write(explain_schedule_nl(scheduler))
else:
    st.info("Fill in the profile above to get started.")
