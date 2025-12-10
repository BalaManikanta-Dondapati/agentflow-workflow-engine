# AgentFlow — Minimal Workflow Engine 

This project implements a **minimal workflow/agent execution engine** with support for:

- Graph-based workflows (nodes, edges, state)
- Conditional branching & iterative execution
- Global tool registry
- Async background run execution
- SQLite-based persistence (both graphs & runs)
- REST API to create graphs, run workflows, and fetch run status
- WebSocket endpoint for real-time log streaming
- A built-in Web UI viewer for WebSocket logs
- A sample end-to-end workflow: **Code Review Agent**


---

##  Features Implemented 

### ✔ Workflow Engine (Core)
- Nodes = Python functions (sync or async)
- Shared mutable `state` passed between nodes
- Edges = routing logic to next node  
  - Supports conditional expressions based on `state`
- Loop detection + `max_steps` safeguard
- Graph class handles:
  - Node execution
  - State updates
  - Transition logic
  - Error handling

### ✔ Tool Registry
- Tools loaded via `app/tools.py`
- Tools are passed to nodes at runtime
- Ensures **safe execution** (no arbitrary imports)

### ✔ Persistence Layer (SQLite)
- Stores graphs:
  - graph_id, start_node, description, nodes, edges
- Stores runs:
  - run_id, graph_id, state snapshots, log, status, timestamps

### ✔ API Endpoints
All endpoints implemented via **FastAPI**.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/graph/create` | Register & persist a new workflow graph |
| POST | `/graph/run` | Start a workflow run (sync/async) |
| GET | `/graph/state/{run_id}` | Get latest run status, logs & state |
| GET | `/graphs` | List all stored graphs |
| WS | `/ws/run/{run_id}` | Stream live run logs |
| GET | `/ws-viewer` | Simple UI to view WebSocket logs |

### ✔ Background Execution + WebSocket Streaming
- Runs execute asynchronously in the background using `asyncio`
- Log messages streamed live to browser clients
- WebSocket viewer UI included at `/ws-viewer`

### ✔ Example Workflow 
**Code Review Agent** with the following nodes:
1. `extract_functions`
2. `check_complexity`
3. `detect_issues`
4. `suggest_improvements` (branch)
5. `manual_review` (branch)

This demonstrates:
- Use of tools
- Conditional branching
- Multi-step workflow execution

---

## Project Structure
```
app/
├── main.py # FastAPI server + endpoints + WS viewer
├── engine.py # Core workflow/graph execution engine
├── tools.py # Tool registry
├── db.py # SQLite persistence
├── workflows/
│ └── code_review.py # Sample workflow node implementations
tests/
└── test_engine.py # Basic unit tests for engine
requirements.txt
README.md
```



## Setup & Installation (Windows / PowerShell)

### 1. Create a virtual environment
```
python -m venv .venv
.venv\Scripts\Activate.ps1
```
### 2. Install dependencies
```
pip install -r requirements.txt
```
### 3. Start the FastAPI server
```
uvicorn app.main:app --reload --port 8000
```
The API will be available at:

- http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs

## Running the Example Workflow

### Option A — Run and wait for result
```
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/graph/run" `
  -ContentType "application/json" `
  -Body '{"graph_id":"code_review_example","initial_state":{"code":"def a():\n print(\"hi\")","threshold":9},"wait":true}' |
  ConvertTo-Json -Depth 6
```
### Option B — Run in background
```
$resp = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/graph/run" `
  -ContentType "application/json" `
  -Body '{"graph_id":"code_review_example","initial_state":{"code":"def a(): pass","threshold":9},"wait":false}'
$resp.run_id
```
### View Live Logs via WebSocket
Open the built-in viewer in your browser:

- http://127.0.0.1:8000/ws-viewer

Paste your run_id → click Connect
You will see:
```
[1] Running node: extract_functions
[2] Running node: check_complexity
[3] Running node: detect_issues
[4] Running node: manual_review
Workflow finished.
```

### Check Run State Anytime
```
Invoke-RestMethod -Uri "http://127.0.0.1:8000/graph/state/<run_id>" | ConvertTo-Json -Depth 6
```

### Returns:

state

log

issues

quality score

timestamps

node transitions

Running Tests
```
pytest -q
```

Expected:
```
1 passed in X.XXs
```

### Conclusion
This project fulfills all assignment requirements:

- Workflow engine

- Graph execution

- Tool registry

- Persistence

- WebSocket streaming

- Example workflow

- Tests

- Clean, modular, production-style structure