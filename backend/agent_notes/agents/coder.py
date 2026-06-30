"""Coding agent (MVP stub).

In the MVP, the coding agent writes a tool spec to disk so a developer (or a future
real LLM call) can fill it in. The interface is intentionally complete so the
interactive agent can call it; the implementation is a stub.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CoderAgent:
    def __init__(self, generated_tools_dir: Path):
        self.dir = generated_tools_dir
        self.dir.mkdir(parents=True, exist_ok=True)

    def request_tool(self, spec: dict[str, Any]) -> dict[str, Any]:
        name = str(spec.get("name", "untitled")).replace("/", "_")
        path = self.dir / f"{name}.spec.json"
        path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        return {
            "ok": True,
            "status": "spec_saved",
            "path": str(path),
            "note": "MVP stub: the coding agent recorded the spec. A real implementation would generate code here.",
        }
