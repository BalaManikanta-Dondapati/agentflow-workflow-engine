import asyncio

def extract_functions(state: dict, tools: dict):
    code = state.get("code", "")
    funcs = [line.strip() for line in code.splitlines() if line.strip().startswith("def ")]
    state["functions"] = funcs
    state.setdefault("quality_score", 0)
    return "check_complexity"

def check_complexity(state: dict, tools: dict):
    funcs = state.get("functions", [])
    complexity_penalty = sum(len(f) for f in funcs) * 0.01
    # initialize quality_score if missing
    state["quality_score"] = state.get("quality_score", 0) + max(0, 10 - complexity_penalty)
    return "detect_issues"

def detect_issues(state: dict, tools: dict):
    code = state.get("code", "")
    detector = tools.get("detect_smells")
    result = detector(code) if detector else {"issues": 0}
    state["issues"] = result.get("issues", 0)
    state["detector_notes"] = result.get("notes", [])
    state["quality_score"] -= state["issues"] * 2
    # branch: if critical issues > 1, go to manual_review else suggest improvements
    if state["issues"] > 1:
        return "manual_review"
    return "suggest_improvements"

def suggest_improvements(state: dict, tools: dict):
    suggestions = []
    if state.get("issues", 0) > 0:
        suggestions.append("Replace prints with logging; resolve TODOs")
    if state.get("quality_score", 0) < 8:
        suggestions.append("Refactor long functions or split responsibilities")
    state["suggestions"] = suggestions
    threshold = state.get("threshold", 9)
    # finish if good enough
    if state.get("quality_score", 0) >= threshold:
        return None
    # otherwise simulate improvement application and loop back
    state["quality_score"] += 1
    return "check_complexity"

def manual_review(state: dict, tools: dict):
    # manual step: mark as blocked and finish
    state["status_message"] = "Requires manual review due to multiple issues"
    return None
