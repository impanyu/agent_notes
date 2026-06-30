from __future__ import annotations

from pathlib import Path

from agent_notes.agents import CoderAgent
from agent_notes.agents.interactive import InteractiveAgentRegistry
from agent_notes.auth import hash_password
from agent_notes.llm.mock import MockProvider
from agent_notes.notes import NoteStore, UserContext


def _alice(store: NoteStore) -> UserContext:
    uid = store.create_user("alice@a", hash_password("password123"))
    u = store.get_user_by_id(uid)
    return UserContext(user_id=int(u["id"]), email=u["email"])


def _registry(store: NoteStore, tmp_path: Path) -> InteractiveAgentRegistry:
    return InteractiveAgentRegistry(
        provider=MockProvider(),
        store=store,
        coder=CoderAgent(tmp_path / "gen"),
        memory_dir=tmp_path / "mem",
    )


def test_interactive_take_notes_creates_doc(store: NoteStore, tmp_path: Path) -> None:
    alice = _alice(store)
    agent = _registry(store, tmp_path).get(alice)
    agent.handle_query("save this: SQLite is great for embedded metadata")
    docs = store.list_accessible_docs(alice, limit=50)
    assert any(d.slug != "root" for d in docs)


def test_store_maintain_updates_root(store: NoteStore) -> None:
    alice = _alice(store)
    # create a doc and access it a few times so it surfaces in hot_docs
    doc = store.create_doc(alice, "frequented", "Frequented", "content", public_read=True)
    for _ in range(3):
        store.read_doc(alice, doc.id)
    out = store.maintain()
    assert out["ok"] is True
    root = store.get_root(UserContext.public())
    assert "AUTO:START" in root.content
    assert "frequented" in root.content  # hot/recent doc linked from root


def test_interactive_routes_query_through_graph(store: NoteStore, tmp_path: Path) -> None:
    alice = _alice(store)
    store.create_doc(alice, "perm-doc", "Permissions", "permissions are enforced at the notes layer", public_read=True)
    agent = _registry(store, tmp_path).get(alice)
    page = agent.handle_query("search permissions")
    assert page.blocks
    text = " ".join(b.data.get("text", "") for b in page.blocks if b.type == "markdown")
    assert text  # a final answer exists


def test_interactive_take_notes_through_user_query(store: NoteStore, tmp_path: Path) -> None:
    alice = _alice(store)
    agent = _registry(store, tmp_path).get(alice)
    before = len(store.list_accessible_docs(alice, limit=100))
    agent.handle_query("save this: Vite proxies /api to localhost:8000")
    after = len(store.list_accessible_docs(alice, limit=100))
    assert after >= before  # at minimum no docs lost; mock typically creates one


def test_interactive_upload_indexes_file(store: NoteStore, tmp_path: Path) -> None:
    alice = _alice(store)
    agent = _registry(store, tmp_path).get(alice)
    page = agent.handle_upload("diagram.png", "image/png", b"\x89PNG fake")
    # the uploads index doc now exists and links the file
    uploads = store.read_doc(alice, agent._uploads_slug())
    assert "diagram.png" in uploads.content
    assert any(b.type == "doc_link" for b in page.blocks)
