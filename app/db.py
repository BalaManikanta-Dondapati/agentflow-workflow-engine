import sqlite3
import json
from pathlib import Path
from typing import Optional, Dict, Any, List

DB_PATH = Path(__file__).parent.parent / "agentflow.db"

def _connect():
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = _connect()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS graphs (
        graph_id TEXT PRIMARY KEY,
        start_node TEXT,
        description TEXT,
        nodes_json TEXT,
        edges_json TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS runs (
        run_id TEXT PRIMARY KEY,
        graph_id TEXT,
        status TEXT,
        state_json TEXT,
        log_json TEXT,
        steps INTEGER,
        started_at REAL,
        finished_at REAL
    )
    """)
    conn.commit()
    conn.close()

def save_graph(graph_id: str, start_node: str, description: Optional[str], nodes: Dict[str,str], edges: Optional[Dict]=None):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("REPLACE INTO graphs (graph_id, start_node, description, nodes_json, edges_json) VALUES (?, ?, ?, ?, ?)",
                (graph_id, start_node, description or "", json.dumps(nodes), json.dumps(edges or {})))
    conn.commit()
    conn.close()

def load_graph(graph_id: str) -> Optional[Dict[str, Any]]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT * FROM graphs WHERE graph_id = ?", (graph_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "graph_id": row["graph_id"],
        "start_node": row["start_node"],
        "description": row["description"],
        "nodes": json.loads(row["nodes_json"] or "{}"),
        "edges": json.loads(row["edges_json"] or "{}")
    }

def create_run(run_id: str, graph_id: str, initial_state: Dict[str, Any], status: str = "queued", started_at: float = None):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("INSERT OR REPLACE INTO runs (run_id, graph_id, status, state_json, log_json, steps, started_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, graph_id, status, json.dumps(initial_state or {}), json.dumps([]), 0, started_at, None))
    conn.commit()
    conn.close()

def update_run_state_and_log(run_id: str, state: Dict[str, Any], log: List[str], steps: int, status: Optional[str]=None, finished_at: Optional[float]=None):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE runs SET state_json = ?, log_json = ?, steps = ?, status = ?, finished_at = ? WHERE run_id = ?",
                (json.dumps(state), json.dumps(log), steps, status or "running", finished_at, run_id))
    conn.commit()
    conn.close()

def load_run(run_id: str) -> Optional[Dict[str, Any]]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "run_id": row["run_id"],
        "graph_id": row["graph_id"],
        "status": row["status"],
        "state": json.loads(row["state_json"] or "{}"),
        "log": json.loads(row["log_json"] or "[]"),
        "steps": row["steps"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"]
    }
