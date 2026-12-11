from app.agent.schemas import BugDraft, ChunkFacts, Classification, FeatureDraft
from app.config import Settings
from app.jira.gateway import JiraError

SETTINGS = Settings(
    _env_file=None,
    groq_api_keys="k",
    jira_url="https://acme.atlassian.net",
    jira_username="bot@acme.com",
    jira_api_token="t",
    jira_project_key="SAND",
    doc_token_budget=3500,
)

BUG = BugDraft(
    summary="Login button does nothing on Safari 17",
    environment="Safari 17, macOS 14",
    steps_to_reproduce=["Open /login", "Enter valid credentials", "Click Login"],
    expected_result="User is signed in",
    actual_result="Nothing happens; console shows TypeError",
    priority="high",
    labels=["Login Page", "safari"],
    components=["Web", "Nonexistent"],
    source_quotes=["the login button does nothing"],
)

FEATURE = FeatureDraft(
    summary="Export cases to CSV",
    background="Admins copy case data by hand.",
    user_story="As an admin, I want CSV export, so that I can report.",
    requirements=["Export button on the case list"],
    acceptance_criteria=["CSV contains all visible columns"],
    priority=None,
)


class FakeLlm:
    def __init__(self, kind="bug", drafts=None):
        self.kind = kind
        self.drafts = drafts or {BugDraft: BUG, FeatureDraft: FEATURE}
        self.structured_calls: list[tuple[type, list]] = []
        self.text_calls = 0

    async def structured(self, schema, messages):
        self.structured_calls.append((schema, messages))
        if schema is Classification:
            return Classification(kind=self.kind, reason="test")
        return self.drafts[schema]

    async def text(self, messages):
        self.text_calls += 1
        return "- condensed fact"


class FakeJira:
    def __init__(self, configured=True, duplicates=None, fail_create=False, settings=SETTINGS):
        self._configured = configured
        self.settings = settings
        self.duplicates = duplicates or []
        self.fail_create = fail_create
        self.created: list[dict] = []
        self.attached: list[tuple] = []
        self.comments: list[tuple] = []
        self.searches: list[str] = []

    @property
    def configured(self):
        return self._configured

    @property
    def project_key(self):
        return self.settings.jira_project_key

    def browse_url(self, key):
        return f"https://acme.atlassian.net/browse/{key}"

    async def project_metadata(self, issue_type):
        return {"issue_type": issue_type, "priorities": ["Highest", "High", "Medium", "Low"],
                "components": ["Web", "API"]}

    async def search(self, jql, limit=5):
        self.searches.append(jql)
        return self.duplicates

    async def create_issue(self, **kwargs):
        if self.fail_create:
            self.fail_create = False
            raise JiraError("Jira call jira_create_issue failed: 503")
        self.created.append(kwargs)
        return "SAND-7"

    async def attach(self, key, paths):
        self.attached.append((key, paths))

    async def comment(self, key, body):
        self.comments.append((key, body))
