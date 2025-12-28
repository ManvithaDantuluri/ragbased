"""
LangGraph Compliance Agent with Multi-Step Reasoning
Safe, production-ready version
"""

import os
import json
import logging
from typing import TypedDict, List, Dict, Any, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

# Optional Claude support (won't crash if missing)
try:
    from langchain_anthropic import ChatAnthropic
except ImportError:
    ChatAnthropic = None

from langgraph.graph import StateGraph, END

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# =========================
# LangGraph State
# =========================
class ComplianceAgentState(TypedDict):
    alert_data: Dict[str, Any]
    portfolio_data: Dict[str, Any]
    violation_analysis: str
    impact_assessment: str
    recommended_actions: List[str]
    email_draft: str
    should_escalate: bool
    reasoning_steps: List[str]


# =========================
# Compliance Agent
# =========================
class ComplianceAgent:
    def __init__(
        self,
        model_name: str = "gpt-4-turbo-preview",
        temperature: float = 0.0,
    ):
        self.model_name = model_name
        self.temperature = temperature
        self.llm = self._init_llm()
        self.graph = self._build_graph()

        logger.info(f"ComplianceAgent initialized using {model_name}")

    # -------------------------
    # LLM Init
    # -------------------------
    def _init_llm(self):
        if "gpt" in self.model_name.lower():
            return ChatOpenAI(
                model=self.model_name,
                temperature=self.temperature,
                api_key=os.getenv("OPENAI_API_KEY"),
            )

        if "claude" in self.model_name.lower():
            if not ChatAnthropic:
                raise RuntimeError("langchain_anthropic not installed")
            return ChatAnthropic(
                model=self.model_name,
                temperature=self.temperature,
                api_key=os.getenv("ANTHROPIC_API_KEY"),
            )

        raise ValueError(f"Unsupported model: {self.model_name}")

    # -------------------------
    # LangGraph
    # -------------------------
    def _build_graph(self) -> StateGraph:
        workflow = StateGraph(ComplianceAgentState)

        workflow.add_node("analyze_violation", self._analyze_violation)
        workflow.add_node("assess_impact", self._assess_impact)
        workflow.add_node("recommend_actions", self._recommend_actions)
        workflow.add_node("draft_email", self._draft_email)

        workflow.set_entry_point("analyze_violation")
        workflow.add_edge("analyze_violation", "assess_impact")
        workflow.add_edge("assess_impact", "recommend_actions")
        workflow.add_edge("recommend_actions", "draft_email")
        workflow.add_edge("draft_email", END)

        return workflow.compile()

    # -------------------------
    # Steps
    # -------------------------
    def _analyze_violation(self, state: ComplianceAgentState) -> ComplianceAgentState:
        alert = state["alert_data"]

        prompt = f"""
You are a senior financial compliance officer.

Alert:
Type: {alert.get("alert_type")}
Severity: {alert.get("severity")}
Message: {alert.get("message")}
Assets: {alert.get("affected_assets", [])}

Explain:
1. Nature of the violation
2. Regulation potentially breached
3. Immediate compliance risks
"""

        response = self.llm.invoke([
            SystemMessage(content="You are a strict compliance expert."),
            HumanMessage(content=prompt)
        ])

        state["violation_analysis"] = response.content
        state["reasoning_steps"] = ["Violation analyzed"]

        return state

    def _assess_impact(self, state: ComplianceAgentState) -> ComplianceAgentState:
        portfolio = state.get("portfolio_data", {})
        alert = state["alert_data"]

        total_value = portfolio.get("total_value", 1)
        exposure = 0.0

        for symbol in alert.get("affected_assets", []):
            pos = portfolio.get("positions", {}).get(symbol, {})
            exposure += pos.get("market_value", 0) / total_value

        prompt = f"""
Violation Analysis:
{state["violation_analysis"]}

Portfolio Exposure: {exposure * 100:.2f}%

Assess financial and regulatory impact.
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])

        state["impact_assessment"] = response.content
        state["reasoning_steps"].append(f"Exposure calculated: {exposure*100:.2f}%")

        return state

    def _recommend_actions(self, state: ComplianceAgentState) -> ComplianceAgentState:
        severity = state["alert_data"].get("severity", "LOW")

        prompt = f"""
Based on:
Violation: {state["violation_analysis"]}
Impact: {state["impact_assessment"]}

Give 3–5 concrete compliance actions.
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])

        actions = [
            line.strip("- ").strip()
            for line in response.content.split("\n")
            if line.strip()
        ][:5]

        state["recommended_actions"] = actions
        state["should_escalate"] = severity in {"CRITICAL", "HIGH"}
        state["reasoning_steps"].append("Recommendations generated")

        return state

    def _draft_email(self, state: ComplianceAgentState) -> ComplianceAgentState:
        alert = state["alert_data"]

        subject = f"[{alert.get('severity')}] Compliance Alert: {alert.get('alert_type')}"

        body = f"""
Subject: {subject}

Summary:
{alert.get('message')}

Violation Analysis:
{state["violation_analysis"]}

Impact:
{state["impact_assessment"]}

Recommended Actions:
- """ + "\n- ".join(state["recommended_actions"])

        state["email_draft"] = body
        state["reasoning_steps"].append("Email drafted")

        return state

    # -------------------------
    # Public API
    # -------------------------
    def process_alert(
        self,
        alert_data: Dict[str, Any],
        portfolio_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:

        initial_state: ComplianceAgentState = {
            "alert_data": alert_data,
            "portfolio_data": portfolio_data or {},
            "violation_analysis": "",
            "impact_assessment": "",
            "recommended_actions": [],
            "email_draft": "",
            "should_escalate": False,
            "reasoning_steps": [],
        }

        try:
            final_state = self.graph.invoke(initial_state)
            final_state["success"] = True
            return final_state

        except Exception as e:
            logger.exception("Compliance agent failed")
            return {
                "success": False,
                "error": str(e),
            }
