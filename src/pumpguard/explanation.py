"""Optional LLM explanation with a deterministic, evidence-grounded fallback."""
import re

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from pumpguard.config import settings

DISCLAIMER = "Educational research signal only. Not investment advice or an accusation of wrongdoing."
BANNED = {"fraud", "criminal", "manipulator", "manipulation", "guilty", "scam", "scheme", "accuse", "pump-and-dump"}


class ExplanationState(TypedDict, total=False):
    symbol: str
    score: float
    factors: list[dict]
    use_llm: bool
    text: str
    valid: bool


def _template(state: ExplanationState) -> ExplanationState:
    names = ", ".join(str(f["name"]).replace("_", " ") for f in state.get("factors", [])[:3]) or "the available trading features"
    return {**state, "text": f"{state.get('symbol', 'This stock')} has an anomaly risk score of {state.get('score', 0):.2f}. The strongest stored signals are {names}. The score describes unusual historical price and volume behaviour; it does not establish a cause.", "valid": True}


def _validate(state: ExplanationState) -> ExplanationState:
    text = state.get("text", "")
    allowed = {str(state.get("score", 0)), f"{state.get('score', 0):.2f}"}
    allowed.update(str(f.get("value")) for f in state.get("factors", []))
    numbers = re.findall(r"(?<!\w)\d+(?:\.\d+)?", text)
    valid = all(any(n == a or n in a for a in allowed) for n in numbers)
    valid = valid and not any(word in text.casefold() for word in BANNED)
    return {**state, "valid": valid}


def _maybe_llm(state: ExplanationState) -> ExplanationState:
    if not settings.openai_api_key or not state.get("use_llm", True):
        return _template(state)
    try:
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage

        score = f"{state.get('score', 0):.2f}"
        factors = ", ".join(f["name"].replace("_", " ") for f in state.get("factors", [])[:3])
        model = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key,
                           temperature=0, timeout=10, max_tokens=120)
        response = model.invoke([
            SystemMessage(content="Write a short, neutral explanation of a statistical trading anomaly. Do not imply wrongdoing or cause. Do not use any numbers except the exact stored score supplied. Do not use accusatory language."),
            HumanMessage(content=f"Symbol: {state.get('symbol')}. Stored score: {score}. Strongest stored factors: {factors}. Explain in one or two sentences.")
        ])
        content = response.content if isinstance(response.content, str) else ""
        return {**state, "text": content.strip() or _template(state)["text"]}
    except Exception:
        return _template(state)


graph = StateGraph(ExplanationState)
graph.add_node("draft", _maybe_llm)
graph.add_node("validate", _validate)
graph.add_node("fallback", _template)
graph.add_edge(START, "draft")
graph.add_edge("draft", "validate")
graph.add_conditional_edges("validate", lambda s: "done" if s.get("valid") else "fallback", {"done": END, "fallback": "fallback"})
graph.add_edge("fallback", END)
explanation_graph = graph.compile()


def explain(symbol: str, score: float, factors: list[dict], allow_llm: bool = True) -> dict:
    result = explanation_graph.invoke({"symbol": symbol, "score": score, "factors": factors, "use_llm": allow_llm})
    return {"text": result["text"], "disclaimer": DISCLAIMER, "grounding_passed": bool(result.get("valid"))}
