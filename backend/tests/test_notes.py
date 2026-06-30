from __future__ import annotations

import pytest

from agent_notes.auth import hash_password
from agent_notes.notes import (
    NoteStore,
    NotFound,
    PermLevel,
    PermissionDenied,
    SubjectType,
    TargetType,
    UserContext,
)


def _make_user(store: NoteStore, email: str) -> UserContext:
    uid = store.create_user(email, hash_password("password123"))
    u = store.get_user_by_id(uid)
    return UserContext(user_id=int(u["id"]), email=u["email"])


def test_root_index_auto_created_and_world_readable(store: NoteStore) -> None:
    public = UserContext.public()
    root = store.get_root(public)
    assert root.slug == "root"
    assert "Root Index" in root.content


def test_owner_can_read_and_edit_private_doc_others_cannot(store: NoteStore) -> None:
    alice = _make_user(store, "alice@x")
    bob = _make_user(store, "bob@x")

    doc = store.create_doc(alice, "alice-private", "Alice's note", "secret content")
    assert doc.owner_id == alice.user_id

    assert store.read_doc(alice, doc.id).content == "secret content"

    with pytest.raises(PermissionDenied):
        store.read_doc(bob, doc.id)
    with pytest.raises(PermissionDenied):
        store.read_doc(UserContext.public(), doc.id)
    with pytest.raises(PermissionDenied):
        store.update_doc(bob, doc.id, content="hax")


def test_public_read_permission_grants_anonymous_access(store: NoteStore) -> None:
    alice = _make_user(store, "alice@y")
    doc = store.create_doc(alice, "alice-public", "Public", "hello world", public_read=True)
    public = UserContext.public()
    assert store.read_doc(public, doc.id).content == "hello world"
    # but public cannot edit
    with pytest.raises(PermissionDenied):
        store.update_doc(public, doc.id, content="edited")


def test_authenticated_subject_grants_logged_in_only(store: NoteStore) -> None:
    alice = _make_user(store, "alice@z")
    bob = _make_user(store, "bob@z")
    doc = store.create_doc(alice, "members-only", "Members Only", "hi")
    store.set_permission(alice, TargetType.DOC, doc.id, SubjectType.AUTHENTICATED, 0, PermLevel.READ)

    # bob (logged in) can read; public cannot
    assert store.read_doc(bob, doc.id).content == "hi"
    with pytest.raises(PermissionDenied):
        store.read_doc(UserContext.public(), doc.id)


def test_links_indexed_on_write(store: NoteStore) -> None:
    alice = _make_user(store, "alice@l")
    a = store.create_doc(alice, "topic-a", "A", "see also [B](doc:topic-b) and [[topic-c|C-page]]", public_read=True)
    b = store.create_doc(alice, "topic-b", "B", "back to [A](doc:topic-a)", public_read=True)
    c = store.create_doc(alice, "topic-c", "C", "", public_read=True)

    out_a = store.outbound_links(alice, a.id)
    targets = sorted([(l.target_type.value, l.target_id) for l in out_a])
    assert (TargetType.DOC.value, b.id) in targets
    assert (TargetType.DOC.value, c.id) in targets

    backlinks_b = store.backlinks(alice, TargetType.DOC, b.id)
    assert any(bl.source_doc_id == a.id for bl in backlinks_b)


def test_list_accessible_filters_to_readable(store: NoteStore) -> None:
    alice = _make_user(store, "alice@list")
    bob = _make_user(store, "bob@list")

    pub = store.create_doc(alice, "pub-doc", "PUB", "content", public_read=True)
    priv = store.create_doc(alice, "priv-doc", "PRIV", "secret")

    alice_list = {d.slug for d in store.list_accessible_docs(alice)}
    bob_list = {d.slug for d in store.list_accessible_docs(bob)}
    pub_list = {d.slug for d in store.list_accessible_docs(UserContext.public())}

    assert {"pub-doc", "priv-doc", "root"} <= alice_list
    assert "priv-doc" not in bob_list
    assert "pub-doc" in bob_list
    assert "pub-doc" in pub_list
    assert "priv-doc" not in pub_list


def test_only_owner_can_change_permissions(store: NoteStore) -> None:
    alice = _make_user(store, "alice@perm")
    bob = _make_user(store, "bob@perm")
    doc = store.create_doc(alice, "alice-prm", "Alice", "x")
    with pytest.raises(PermissionDenied):
        store.set_permission(bob, TargetType.DOC, doc.id, SubjectType.PUBLIC, 0, PermLevel.READ)
    # Alice can grant
    store.set_permission(alice, TargetType.DOC, doc.id, SubjectType.PUBLIC, 0, PermLevel.READ)
    assert store.read_doc(UserContext.public(), doc.id).content == "x"


def test_graph_view_respects_permissions(store: NoteStore) -> None:
    alice = _make_user(store, "alice@g")
    bob = _make_user(store, "bob@g")
    a = store.create_doc(alice, "g-pub", "G Pub", "links to [priv](doc:g-priv)", public_read=True)
    store.create_doc(alice, "g-priv", "G Priv", "secret")  # private

    # Alice sees both docs and the edge between them
    g_alice = store.graph_view(alice)
    slugs_alice = {n["slug"] for n in g_alice["nodes"] if n["type"] == "doc"}
    assert {"g-pub", "g-priv", "root"} <= slugs_alice
    assert any(e["source"] == f"doc:{a.id}" for e in g_alice["edges"])

    # Bob only sees the public node; the edge to the private doc is hidden
    g_bob = store.graph_view(bob)
    slugs_bob = {n["slug"] for n in g_bob["nodes"] if n["type"] == "doc"}
    assert "g-pub" in slugs_bob
    assert "g-priv" not in slugs_bob
    assert all(e["target"] != f"doc:{store.read_doc(alice, 'g-priv').id}" for e in g_bob["edges"])


def test_file_upload_and_permission_gate(store: NoteStore) -> None:
    alice = _make_user(store, "alice@f")
    bob = _make_user(store, "bob@f")
    f = store.upload_file(alice, "a.bin", "application/octet-stream", b"hello", public_read=False)
    with pytest.raises(PermissionDenied):
        store.read_file_bytes(bob, f.id)
    meta, content = store.read_file_bytes(alice, f.id)
    assert content == b"hello"
