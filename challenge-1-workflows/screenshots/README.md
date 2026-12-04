# Screenshots

Evidence for Challenge 1. Each file is also shown inline in the main [README](../README.md#evidence). All four come from one playground session (event request → revision → approve).

| File | What it shows |
|---|---|
| `01_agents_running_in_order.png` | Workflow graph with the path START → intake → research → audit → writer → review, and the workflow paused on `adk_request_input` asking whether the plan is adequate |
| `02_revised_plan_after_feedback.png` | After the organizer's feedback: the `revise` route back to `plan_writer_agent` (`2x` on the graph) and the revised checklist |
| `03_approved_event_safety_plan.png` | After `approve`: `publish_plan` ran, the workflow reached END, and the final plan is shown |
| `04_session_state.png` | State panel: `event_request`, `organizer_feedback` and `logistics_research` shared between agents |
