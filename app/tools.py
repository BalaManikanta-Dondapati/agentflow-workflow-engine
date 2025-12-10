# app/tools.py
def detect_smells(code: str):
    """
    Simple heuristic detector:
    - counts TODO markers
    - flags plain prints (suggest logging)
    """
    issues = 0
    notes = []
    if "TODO" in code or "# TODO" in code:
        issues += 1
        notes.append("Found TODO")
    if "print(" in code and "logging" not in code:
        issues += 1
        notes.append("Use logging instead of print")
    return {"issues": issues, "notes": notes}

# Expose TOOLS dict used by the engine
TOOLS = {
    "detect_smells": detect_smells
}
