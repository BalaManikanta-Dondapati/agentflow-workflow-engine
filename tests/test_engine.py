import asyncio
from app.engine import Graph

def node_a(state, tools):
    state["a"] = 1
    return "b"

def node_b(state, tools):
    state["b"] = state.get("a",0) + 1
    return None

def test_basic_graph_run():
    g = Graph(nodes={"a": node_a, "b": node_b})
    res = asyncio.get_event_loop().run_until_complete(g.run("a", {}))
    assert res["state"]["a"] == 1
    assert res["state"]["b"] == 2
