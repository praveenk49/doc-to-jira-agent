"""Shrink a long document to fit one Groq request (map-reduce over chunks).

Each chunk request stays far below Groq's ~8k-token per-request cap. Chunks are processed one at
a time; there is no waiting or throttling.
"""

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.agent.deps import Deps
from app.agent.nodes._common import emit, estimate_tokens, guarded
from app.agent.prompts import condense_messages
from app.llm.groq import LlmError

CHUNK_CHARS = 10_000      # ~2,500 tokens
CHUNK_OVERLAP = 400
MAX_ROUNDS = 3
MAX_DOC_TOKENS = 120_000  # beyond this, ask the user to split the document


class DocumentTooLong(LlmError):
    pass


def make(deps: Deps):
    budget = deps.settings.doc_token_budget
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_CHARS, chunk_overlap=CHUNK_OVERLAP)

    @guarded
    async def condense(state: dict) -> dict:
        text = state["doc_text"]
        if estimate_tokens(text) <= budget:
            return {}
        if estimate_tokens(text) > MAX_DOC_TOKENS:
            raise DocumentTooLong(
                f"The document is too long (~{estimate_tokens(text):,} tokens). Split it into smaller files."
            )

        for round_no in range(1, MAX_ROUNDS + 1):
            chunks = splitter.split_text(text)
            facts = []
            for i, chunk in enumerate(chunks, 1):
                emit(f"Condensing long document: part {i} of {len(chunks)}")
                facts.append(await deps.llm.text(condense_messages(state["file_name"], i, len(chunks), chunk)))
            text = "\n".join(f.strip() for f in facts if "(nothing relevant)" not in f)
            if estimate_tokens(text) <= budget:
                break
        if estimate_tokens(text) > budget:
            text = text[: budget * 4] + "\n[… condensed text truncated]"
        return {"doc_text": text, "condensed": True}

    return condense
