# app/main.py
import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import Dict, Any, Optional
import uuid
import asyncio
import time

from app.engine import Graph
from app.tools import TOOLS
from app.workflows.code_review import (
    extract_functions, check_complexity, detect_issues, suggest_improvements, manual_review
)
from app import db  # persistence module

app = FastAPI(title="AgentFlow - Workflow Engine")

# In-memory registries (still used for live operations)
GRAPHS: Dict[str, Dict[str, Any]] = {}
RUNS: Dict[str, Dict[str, Any]] = {}

# Available node functions
AVAILABLE_NODES = {
    "extract_functions": extract_functions,
    "check_complexity": check_complexity,
    "detect_issues": detect_issues,
    "suggest_improvements": suggest_improvements,
    "manual_review": manual_review
}

# --- WebSocket manager for run log streaming ---
class RunWebSocketManager:
    def __init__(self):
        self._connections: Dict[str, WebSocket] = {}

    async def connect(self, run_id: str, websocket: WebSocket):
        await websocket.accept()
        self._connections[run_id] = websocket

    def disconnect(self, run_id: str):
        if run_id in self._connections:
            try:
                # attempt to close websocket cleanly
                ws = self._connections[run_id]
                asyncio.create_task(ws.close())
            except Exception:
                pass
            del self._connections[run_id]

    async def send(self, run_id: str, message: str):
        ws = self._connections.get(run_id)
        if ws:
            try:
                await ws.send_text(message)
            except Exception:
                self.disconnect(run_id)

WS_MANAGER = RunWebSocketManager()

# init DB on startup
@app.on_event("startup")
def startup():
    db.init_db()
    # register example graph (and persist it)
    nodes = {name: AVAILABLE_NODES[name] for name in [
        "extract_functions", "check_complexity", "detect_issues", "suggest_improvements", "manual_review"
    ]}
    graph = Graph(nodes=nodes, edges={})
    gid = "code_review_example"
    GRAPHS[gid] = {"graph": graph, "start_node": "extract_functions", "description": "Demo Code Review workflow"}
    # persist a simplified graph record (node keys only)
    db.save_graph(gid, "extract_functions", "Demo Code Review workflow", {k: k for k in nodes.keys()}, {})

class CreateGraphReq(BaseModel):
    graph_id: Optional[str]
    nodes: Dict[str, str]  # node_name -> available_node_key
    start_node: str
    edges: Optional[Dict[str, Any]] = None
    description: Optional[str] = None

class RunGraphReq(BaseModel):
    graph_id: str
    initial_state: Optional[Dict[str, Any]] = None
    max_steps: Optional[int] = 1000
    wait: Optional[bool] = False

    # ensure pydantic sets default empty dict if None
    def dict(self, *args, **kwargs):
        d = super().dict(*args, **kwargs)
        if d.get("initial_state") is None:
            d["initial_state"] = {}
        return d

@app.post("/graph/create")
async def create_graph(req: CreateGraphReq):
    gid = req.graph_id or str(uuid.uuid4())
    if gid in GRAPHS:
        raise HTTPException(status_code=400, detail="graph_id already exists")
    # validate nodes
    nodes = {}
    for node_name, node_key in req.nodes.items():
        fn = AVAILABLE_NODES.get(node_key)
        if fn is None:
            raise HTTPException(status_code=400, detail=f"Unknown node key: {node_key}")
        nodes[node_name] = fn
    graph = Graph(nodes=nodes, edges=req.edges or {})
    GRAPHS[gid] = {"graph": graph, "start_node": req.start_node, "description": req.description}
    # persist
    db.save_graph(gid, req.start_node, req.description, {k: v for k, v in req.nodes.items()}, req.edges or {})
    return {"graph_id": gid, "message": "Graph created and persisted"}

async def _run_graph_async(run_id: str, graph: Graph, start_node: str, initial_state: Dict[str, Any], max_steps: int):
    start_ts = time.time()
    # create in DB (graph_id unknown here; the API caller recorded it earlier)
    db.create_run(run_id, "unknown", initial_state, status="running", started_at=start_ts)

    def logger(msg: str):
        entry = RUNS.get(run_id)
        if entry is not None:
            entry["log"].append(msg)
            # update DB live
            try:
                db.update_run_state_and_log(run_id, entry.get("state", {}), entry["log"], entry.get("steps", 0), status=entry.get("status"))
            except Exception:
                pass
            # stream via websocket if client connected
            # schedule send asynchronously
            asyncio.create_task(WS_MANAGER.send(run_id, msg))

    # set initial runtime metadata
    RUNS[run_id]["status"] = "running"
    RUNS[run_id]["started_at"] = start_ts
    # run the graph
    result = await graph.run(start_node, initial_state, tools=TOOLS, max_steps=max_steps, run_logger=logger)
    # finalize
    finished_ts = time.time()
    if "error" in result:
        RUNS[run_id]["status"] = "error"
        RUNS[run_id]["error"] = result.get("error")
    else:
        RUNS[run_id]["status"] = "finished"
    RUNS[run_id]["state"] = result.get("state")
    RUNS[run_id]["steps"] = result.get("steps")
    RUNS[run_id]["finished_at"] = finished_ts
    # persist final
    try:
        db.update_run_state_and_log(run_id, RUNS[run_id]["state"], RUNS[run_id]["log"], RUNS[run_id]["steps"], status=RUNS[run_id]["status"], finished_at=finished_ts)
    except Exception:
        pass

@app.post("/graph/run")
async def run_graph(req: RunGraphReq):
    # ensure initial_state is a dict (handle pydantic default)
    body = req.dict()
    initial_state = dict(body.get("initial_state", {}))
    entry = GRAPHS.get(req.graph_id)
    if not entry:
        # attempt to load persisted graph and rehydrate
        loaded = db.load_graph(req.graph_id)
        if not loaded:
            raise HTTPException(status_code=404, detail="Graph not found.")
        # rehydrate nodes using AVAILABLE_NODES mapping
        nodes = {}
        for node_name, node_key in loaded["nodes"].items():
            fn = AVAILABLE_NODES.get(node_key)
            if fn is None:
                raise HTTPException(status_code=500, detail=f"Cannot rehydrate node {node_key}")
            nodes[node_name] = fn
        graph = Graph(nodes=nodes, edges=loaded.get("edges", {}))
        GRAPHS[req.graph_id] = {"graph": graph, "start_node": loaded["start_node"], "description": loaded.get("description")}
        entry = GRAPHS[req.graph_id]

    graph: Graph = entry["graph"]
    start_node = entry.get("start_node", initial_state.get("start_node")) or initial_state.get("start_node") or entry["start_node"]
    run_id = str(uuid.uuid4())
    RUNS[run_id] = {
        "state": dict(initial_state),
        "status": "queued",
        "log": [],
        "steps": 0
    }
    # insert into DB and schedule background task
    db.create_run(run_id, req.graph_id, initial_state, status="queued", started_at=time.time())
    task = asyncio.create_task(_run_graph_async(run_id, graph, start_node, dict(initial_state), req.max_steps))
    RUNS[run_id]["task"] = task
    if req.wait:
        await task
        return {"run_id": run_id, "final_state": RUNS[run_id].get("state"), "log": RUNS[run_id]["log"], "status": RUNS[run_id]["status"]}
    return {"run_id": run_id, "status": "started"}

@app.get("/graph/state/{run_id}")
async def get_run_state(run_id: str):
    run = RUNS.get(run_id)
    if not run:
        # attempt to load from DB
        loaded = db.load_run(run_id)
        if not loaded:
            raise HTTPException(status_code=404, detail="Run ID not found")
        return loaded
    return {
        "run_id": run_id,
        "status": run.get("status"),
        "state": run.get("state"),
        "log": run.get("log"),
        "steps": run.get("steps"),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at")
    }

@app.get("/graphs")
async def list_graphs():
    # return persisted graphs (and optionally in-memory ones)
    from app.db import _connect
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT graph_id, start_node, description FROM graphs")
    rows = cur.fetchall()
    conn.close()
    out = {}
    for r in rows:
        out[r["graph_id"]] = {"start_node": r["start_node"], "description": r["description"]}
    # merge in-memory graphs that might not be persisted
    for gid, info in GRAPHS.items():
        out.setdefault(gid, {"start_node": info.get("start_node"), "description": info.get("description")})
    return out

# WebSocket endpoint for streaming run logs
@app.websocket("/ws/run/{run_id}")
async def websocket_run_logs(websocket: WebSocket, run_id: str):
    await WS_MANAGER.connect(run_id, websocket)
    try:
        # send existing logs first (if any)
        run = RUNS.get(run_id)
        if run:
            for line in run.get("log", []):
                await websocket.send_text(line)
        else:
            # if not in-memory, load from DB
            loaded = db.load_run(run_id)
            if loaded:
                for line in loaded.get("log", []):
                    await websocket.send_text(line)
        # keep connection open until client disconnects
        while True:
            try:
                await websocket.receive_text()  # keepalive; no action
            except WebSocketDisconnect:
                break
    finally:
        WS_MANAGER.disconnect(run_id)

# Hosted WS viewer UI (served from same origin to avoid CSP issues)
@app.get("/ws-viewer", response_class=HTMLResponse)
async def ws_viewer():
    html = """<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>AgentFlow WS Viewer</title>
  <style>
    body { font-family: Inter, Arial; margin: 18px; background:#0f1115; color:#e6eef8 }
    label, button { font-size:14px }
    #out { background:#0b1220; color:#d7f3ff; padding:12px; height:380px; overflow:auto; border-radius:6px; border:1px solid #233043 }
    input { width:480px; padding:8px; border-radius:6px; border:1px solid #2b3b4a; background:#0b1220; color:#e6eef8 }
    .row { margin:8px 0 }
    .muted { color:#99a3b2; font-size:13px }
  </style>
</head>
<body>
  <h2>AgentFlow — WebSocket Run Viewer</h2>
  <div class="row">
    <label>Run ID: &nbsp;</label><input id="runid" placeholder="paste run id here" />
    <button id="connect">Connect</button>
    <button id="clear">Clear</button>
  </div>
  <div class="row muted">Open the run in another terminal with <code>POST /graph/run</code> (wait=false) to stream logs here.</div>
  <pre id="out"></pre>

  <script>
    const out = document.getElementById('out');
    function log(s){ out.textContent += s + "\\n"; out.scrollTop = out.scrollHeight; }
    document.getElementById('connect').onclick = function () {
      const runId = document.getElementById('runid').value.trim();
      if (!runId) return alert('Enter run id');
      const url = `ws://${location.host}/ws/run/${runId}`;
      log(`Connecting to ${url} ...`);
      const ws = new WebSocket(url);
      ws.onopen = () => log('WS Connected');
      ws.onmessage = (e) => log('LOG: ' + e.data);
      ws.onerror = (e) => log('WS Error');
      ws.onclose = () => log('WS Closed');
      // allow reconnect by closing previous connection if any
      if (window._agentflow_ws && window._agentflow_ws.readyState === WebSocket.OPEN) {
        try { window._agentflow_ws.close(); } catch (e) {}
      }
      window._agentflow_ws = ws;
    };
    document.getElementById('clear').onclick = () => { out.textContent = ''; }
  </script>
</body>
</html>"""
    return HTMLResponse(content=html, status_code=200)

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
