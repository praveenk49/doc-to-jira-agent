import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.deps import Deps
from app.agent.graph import build_graph
from app.api import chat, files
from app.config import get_settings
from app.jira.gateway import open_jira_gateway
from app.llm.groq import get_llm_pool

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    pool = get_llm_pool()
    async with (
        open_jira_gateway() as jira,
        AsyncSqliteSaver.from_conn_string(str(settings.checkpoint_db)) as saver,
    ):
        app.state.pool = pool
        app.state.jira = jira
        app.state.graph = build_graph(Deps(llm=pool, jira=jira, settings=settings), saver)
        yield


app = FastAPI(title="Doc to Jira Agent", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(files.router)
app.include_router(chat.router)


@app.get("/api/health")
def health(request: Request) -> dict:
    return {
        "status": "ok",
        "groq": request.app.state.pool.status(),
        "jira_configured": request.app.state.jira.configured,
        "jira_project": settings.jira_project_key,
        "bug_type": settings.jira_bug_type,
        "feature_type": settings.jira_feature_type,
    }
