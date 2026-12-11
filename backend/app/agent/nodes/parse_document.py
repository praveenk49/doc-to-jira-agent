import asyncio
from pathlib import Path

from app.agent.deps import Deps
from app.agent.nodes._common import emit, guarded
from app.parsing.extractors import extract_text


def make(deps: Deps):
    @guarded
    async def parse_document(state: dict) -> dict:
        emit(f"Reading {state['file_name']}")
        text = await asyncio.to_thread(extract_text, Path(state["file_path"]))
        return {"doc_text": text, "condensed": False, "error": None}

    return parse_document
