from langgraph.graph import StateGraph, START, END

from backend.app.graph.state import EmailAgentState
from backend.app.graph.nodes.classify_node import classify_node
from backend.app.graph.nodes.extract_node import extract_node
from backend.app.graph.nodes.supervisor_node import supervisor_node
from backend.app.graph.nodes.proposal_node import propose_actions_node
from backend.app.graph.nodes.smart_reply_node import smart_reply_node


def build_email_copilot_graph():
    """The analysis graph can produce proposals and a draft, never execute them."""
    builder = StateGraph(EmailAgentState)
    builder.add_node("classify", classify_node)
    builder.add_node("extract", extract_node)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("propose_actions", propose_actions_node)
    builder.add_node("smart_reply", smart_reply_node)
    builder.add_edge(START, "classify")
    builder.add_edge("classify", "extract")
    builder.add_edge("extract", "supervisor")
    builder.add_edge("supervisor", "propose_actions")
    builder.add_edge("propose_actions", "smart_reply")
    builder.add_edge("smart_reply", END)
    return builder.compile()


email_graph = build_email_copilot_graph()
