"""Reject accidental personal configuration and live state in harness source."""
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parents[1]
paths = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=root, text=True).splitlines()
errors = []
for relative in paths:
    path = root / relative
    if any(part in {"custom", "state", "credentials", ".openchamber"} for part in Path(relative).parts):
        errors.append(relative + ": local state must be ignored")
    if path.suffix not in {".py", ".js", ".mjs", ".ps1", ".md", ".json", ".yml"} or relative == "scripts/check-boundaries.py":
        continue
    text = path.read_text(encoding="utf-8")
    if re.search(r"[A-Za-z]:[/\\]Users[/\\](?!Public|example)[^/\\\s]+", text):
        errors.append(relative + ": personal absolute path")
    if any(term in text for term in ["tools-wedding", "process-venue-email", "WeddingPlanning", "DnD/Wedding"]):
        errors.append(relative + ": project-specific workflow")
if errors:
    raise SystemExit("\n".join(errors))
print("Harness boundaries passed")
