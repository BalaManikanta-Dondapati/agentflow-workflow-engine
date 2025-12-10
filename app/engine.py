import asyncio
from typing import Callable, Dict, Any, Optional, List, Tuple, Union
import traceback

NodeFunc = Callable[[Dict[str, Any], Dict[str, Callable]], Union[Optional[str], Tuple[Optional[str], str]]]

class Graph:
    """
    Graph holds nodes (name -> function) and edges.
    Edges format:
      - edges[node] = "next_node"  # simple
      - edges[node] = [
            {"cond": "state.get('x') > 5", "next": "A"},
            {"cond": "True", "next": "B"}  # fallback
        ]
    If edges are not provided for a node, engine will rely on the node's returned next.
    Node functions may return:
      - "next_node" (str)
      - None (finish)
      - ("next_node", "message") tuple (message logged)
    """
    def __init__(self, nodes: Dict[str, NodeFunc], edges: Optional[Dict[str, Any]] = None):
        self.nodes = nodes
        self.edges = edges or {}

    async def _maybe_await(self, fn, state, tools):
        if asyncio.iscoroutinefunction(fn):
            return await fn(state, tools)
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, fn, state, tools)

    async def run(self, start_node: str, initial_state: Dict[str, Any], tools: Dict[str, Callable]=None, max_steps: int = 1000, run_logger: Optional[Callable[[str], None]] = None):
        """
        Run graph synchronously (awaitable). Returns final state and logs.
        run_logger is a callable that receives log strings (used to stream logs).
        """
        state = dict(initial_state)
        tools = tools or {}
        log: List[str] = []
        def _log(s: str):
            log.append(s)
            if run_logger:
                try:
                    run_logger(s)
                except Exception:
                    pass

        current = start_node
        steps = 0
        try:
            while current:
                steps += 1
                if steps > max_steps:
                    _log("Max steps reached, aborting.")
                    break
                fn = self.nodes.get(current)
                if fn is None:
                    _log(f"Node '{current}' not found. Stopping.")
                    break
                _log(f"[{steps}] Running node: {current}")
                res = await self._maybe_await(fn, state, tools)
                # allow node to return (next, msg) or just next
                if isinstance(res, tuple) and len(res) == 2:
                    next_node, msg = res
                else:
                    next_node, msg = (res, None)
                if msg:
                    _log(f"Node {current} message: {msg}")

                # resolve explicit edges precedence:
                if current in self.edges:
                    node_edges = self.edges[current]
                    # simple string -> next mapping
                    if isinstance(node_edges, str):
                        resolved = node_edges
                        _log(f"Edge override: {current} -> {resolved}")
                        current = resolved
                        continue
                    # list of conditions
                    if isinstance(node_edges, list):
                        chosen = None
                        for cond in node_edges:
                            # cond is dict with 'cond' and 'next'
                            expr = cond.get("cond", "False")
                            try:
                                if eval(expr, {}, {"state": state}):
                                    chosen = cond.get("next")
                                    _log(f"Edge condition matched on {current}: {expr} -> {chosen}")
                                    break
                            except Exception as e:
                                _log(f"Error evaluating condition '{expr}' for node '{current}': {e}")
                        if chosen is not None:
                            current = chosen
                            continue
                # fallback: use node-returned next_node
                current = next_node
            _log("Workflow finished.")
            return {"state": state, "log": log, "steps": steps}
        except Exception as e:
            _log(f"Execution error: {e}")
            _log(traceback.format_exc())
            return {"state": state, "log": log, "steps": steps, "error": str(e)}
