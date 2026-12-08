"""The agents registered by `wire()` (spec agent-register D2): one entry per place where a model picks the next step.

Adding an agent means adding one entry here. `tests/test_agent_register.py` checks the entries against the code."""
from __future__ import annotations

from arp.platform.agent.agents import AgentSpec, HumanGate

_ASK = ("POST /api/ask", "POST /api/agent/asks")
_EXPLORE = ("POST /api/agent/explorations", "POST /api/agent/explorations/{exploration_id}/miniapp")
_PLANS = ("POST /api/plans", "POST /api/plans/{plan_id}/replan", "POST /api/agent/explorations/{exploration_id}/plan")


def _agent(id: str, name: str, summary: str, routes: tuple[str, ...], outputs: tuple[str, ...],
           capabilities: tuple[str, ...] = (), human_gate: HumanGate | None = None) -> AgentSpec:
    return AgentSpec(id, name, summary, routes, "llm_model", outputs, capabilities, human_gate)


PLATFORM_AGENTS: tuple[AgentSpec, ...] = (
    _agent("ask_arp", "Ask ARP", "Answers a question from ARP's stored data or says it cannot.", _ASK, ("AskRouting",)),
    _agent("explore", "Explore", "Writes Python that reads the semantic layer to answer an open question.",
           _EXPLORE, ("PythonExplorationCode", "MiniApp"), ("lane:sandbox",), "accept"),
    _agent("plan_drafter", "Plan drafter", "Turns a brief into a plan of steps that a person approves before it runs.",
           _PLANS, ("PlanSteps",), ("lane:plan",), "approve"),
    _agent("present", "Present", "Gathers facts and drafts a storyline for a deck.", ("POST /api/agent/presentations",),
           ("GatherPlan", "Storyline"), ("aggregate_holdings", "query_facts", "query_operations"), "storyline_review"),
    _agent("quant_loop", "Quant Loop", "Runs several rounds of analysis code, each choosing the next action.",
           ("POST /api/agent/explorations",), ("QuantTurnAction",), ("lane:sandbox",), "accept"),
    _agent("research_desk", "Research Desk", "Splits a question, looks it up in the documents and answers with sources.",
           ("POST /api/desk/chats/{chat_id}/turns",), ("DeskSubQuestions", "DeskAnswer")),
    _agent("analyst", "Analyst", "Builds a theme universe with page evidence, rates it, checks claims and drafts a deck.",
           ("POST /api/analyst/briefs", "POST /api/analyst/runs"), ("AnalystBrief", "AnalystPackage"), (), "approve"),
    _agent("turn_router", "Agent turn router", "Picks which read, plan or exploration answers a question.",
           ("POST /api/agent/turns",), ("TurnRouting",), ("reads",)),
)
