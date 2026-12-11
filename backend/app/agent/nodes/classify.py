from app.agent.deps import Deps
from app.agent.nodes._common import emit, guarded
from app.agent.prompts import classify_messages
from app.agent.schemas import Classification


def make(deps: Deps):
    @guarded
    async def classify(state: dict) -> dict:
        emit("Working out whether this is a bug or a feature")
        result = await deps.llm.structured(
            Classification,
            classify_messages(state.get("user_message", ""), state["file_name"], state["doc_text"]),
        )
        return {"kind": result.kind, "kind_reason": result.reason}

    return classify
