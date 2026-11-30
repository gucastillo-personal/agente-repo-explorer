from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph import StateGraph, MessagesState, START
from langgraph.prebuilt import ToolNode, tools_condition

from agent_system import MAX_TOKENS, MODEL, SYSTEM
from tools import tools

RECURSION_LIMIT = 25  # pasos del grafo (agent y tools cuentan por separado)

llm = ChatAnthropic(model=MODEL, max_tokens=MAX_TOKENS).bind_tools(tools)


def call_model(state: MessagesState):
    reply = llm.invoke([SystemMessage(content=SYSTEM)] + state["messages"])
    return {"messages": [reply]}


builder = StateGraph(MessagesState)
builder.add_node("agent", call_model)
builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", tools_condition)
builder.add_edge("tools", "agent")
graph = builder.compile()


def text_of(message):
    content = message.content
    if isinstance(content, list):  # a veces llega como lista de bloques
        content = "".join(b["text"] for b in content if b.get("type") == "text")
    return content


def run_agent(question):
    answer = ""
    try:
        for update in graph.stream(
            {"messages": [("user", question)]},
            {"recursion_limit": RECURSION_LIMIT},
            stream_mode="updates",
        ):
            for node, output in update.items():
                if node != "agent":
                    continue
                message = output["messages"][-1]
                for call in message.tool_calls:
                    print(f"-> {call['name']}({call['args']})")
                answer = text_of(message)
    except GraphRecursionError:
        return (f"Se alcanzó el límite de {RECURSION_LIMIT} pasos del grafo "
                "sin una respuesta final.")
    return answer


if __name__ == "__main__":
    while True:
        q = input("\nPregunta (enter para salir): ").strip()
        if not q:
            break
        print(run_agent(q))
