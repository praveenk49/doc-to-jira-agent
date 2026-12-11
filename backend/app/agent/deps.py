from dataclasses import dataclass

from app.config import Settings
from app.jira.gateway import JiraGateway
from app.llm.groq import Llm


@dataclass
class Deps:
    llm: Llm
    jira: JiraGateway
    settings: Settings
