# doc-to-jira-agent

Upload a document in chat; an AI agent drafts a Jira Cloud **Bug** or **Story** from it, shows it to you
for review, and creates it after you approve.

Stack: React + Vite (frontend), FastAPI + LangGraph + LangChain (backend), Groq (LLM),
`mcp-atlassian` MCP server (Jira).

## Setup

1. Copy `.env.example` to `.env` and fill in the Groq key and the Jira service-account details.
   Use a **sandbox** project key while developing.
2. Backend:
   ```bash
   cd backend
   python -m venv .venv
   .venv/Scripts/python -m pip install -e ".[dev]"
   .venv/Scripts/python scripts/check_setup.py
   .venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
   ```
3. Frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open http://localhost:5173.

The Jira service account needs *Browse projects*, *Create issues*, *Add comments* and
*Create attachments* on the target project.
