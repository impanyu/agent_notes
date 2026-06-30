"""Per-user memory for the interactive agent."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..llm import Message


@dataclass
class UserMemory:
    user_id: int
    path: Path
    facts: list[str] = field(default_factory=list)
    recent_turns: list[dict[str, Any]] = field(default_factory=list)  # serialized Message dicts
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    MAX_TURNS = 20

    @classmethod
    def load(cls, user_id: int, dir_: Path) -> "UserMemory":
        dir_.mkdir(parents=True, exist_ok=True)
        path = dir_ / f"{user_id}.json"
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
            return cls(
                user_id=user_id,
                path=path,
                facts=list(data.get("facts", [])),
                recent_turns=list(data.get("recent_turns", [])),
            )
        return cls(user_id=user_id, path=path)

    def add_turn(self, role: str, content: str) -> None:
        with self._lock:
            self.recent_turns.append({"role": role, "content": content})
            if len(self.recent_turns) > self.MAX_TURNS:
                self.recent_turns = self.recent_turns[-self.MAX_TURNS :]
            self._save()

    def add_fact(self, fact: str) -> None:
        with self._lock:
            if fact and fact not in self.facts:
                self.facts.append(fact)
                self._save()

    def as_prior_messages(self) -> list[Message]:
        return [Message(role=t["role"], content=t["content"]) for t in self.recent_turns if t["role"] in ("user", "assistant")]

    def _save(self) -> None:
        # public user (id 0) is shared; don't persist it
        if self.user_id <= 0:
            return
        self.path.write_text(
            json.dumps({"facts": self.facts, "recent_turns": self.recent_turns}, indent=2),
            encoding="utf-8",
        )
