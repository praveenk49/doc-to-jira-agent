from app.agent.deps import Deps


def make(deps: Deps):
    async def respond(state: dict) -> dict:
        outcome = state.get("outcome")
        key, url = state.get("issue_key"), state.get("issue_url")
        issue_type = (state.get("metadata") or {}).get("issue_type", "issue")

        if outcome == "created":
            text = f"Created {issue_type} [{key}]({url}): {state['draft']['summary']}"
            if state.get("attach_note"):
                text += f"\n\n{state['attach_note']}"
        elif outcome == "commented":
            text = f"Added the report as a comment on [{key}]({url})."
        elif outcome == "cancelled":
            text = "Cancelled. Nothing was created in Jira."
        else:
            outcome = "failed"
            text = f"Stopped: {state.get('error') or 'unknown error'}"
        return {"outcome": outcome, "result": text}

    return respond
