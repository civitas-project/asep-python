"""Typed information contracts and authorization policy (ARCH §3, §10)."""

from asep.core.information import (
    AuthorizationPolicy,
    Decision,
    SourceRef,
    WorkspaceScope,
    authorization_policy_for,
    content_digest,
    make_ref_id,
)


def test_content_digest_is_sha256_of_exact_bytes() -> None:
    assert (
        content_digest(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_ref_id_deterministic_and_workspace_scoped() -> None:
    a = make_ref_id("ws-1", "src/x.py")
    assert a == make_ref_id("ws-1", "src/x.py")
    assert a != make_ref_id("ws-2", "src/x.py")
    assert a.startswith("src_")
    # opaque: raw path must not be recoverable from the ref text
    assert "src/x.py" not in a


def test_scope_from_root_is_stable(tmp_path) -> None:
    s1 = WorkspaceScope.from_root(tmp_path)
    s2 = WorkspaceScope.from_root(tmp_path.resolve())
    assert s1.workspace_id == s2.workspace_id
    assert s1.root == tmp_path.resolve()


def test_policy_allows_normal_in_root_path(tmp_path) -> None:
    policy: AuthorizationPolicy = authorization_policy_for(tmp_path)
    assert policy.decide(tmp_path / "src" / "x.py") is Decision.ALLOW


def test_policy_denies_path_escape(tmp_path) -> None:
    policy = authorization_policy_for(tmp_path)
    assert policy.decide(tmp_path / ".." / "secret.txt") is Decision.DENY
    assert policy.decide(tmp_path / "a" / ".." / ".." / "secret.txt") is Decision.DENY


def test_policy_denies_secrets_and_credentials(tmp_path) -> None:
    policy = authorization_policy_for(tmp_path)
    for name in (".env", "id_rsa", "server.pem", "credentials.json", "token.key"):
        assert policy.decide(tmp_path / name) is Decision.DENY, name


def test_policy_denies_vcs_internals(tmp_path) -> None:
    policy = authorization_policy_for(tmp_path)
    assert policy.decide(tmp_path / ".git" / "config") is Decision.DENY


def test_policy_symlink_escape_denied(tmp_path) -> None:
    outside = tmp_path.parent / "outside-target.txt"
    outside.write_text("secret")
    ws = tmp_path / "ws"
    ws.mkdir()
    link = ws / "link.txt"
    link.symlink_to(outside)
    policy = authorization_policy_for(ws)
    assert policy.decide(link) is Decision.DENY


def test_policy_in_root_symlink_denied_by_default(tmp_path) -> None:
    target = tmp_path / "real.txt"
    target.write_text("data")
    link = tmp_path / "alias.txt"
    link.symlink_to(target)
    policy = authorization_policy_for(tmp_path)
    assert policy.decide(link) is Decision.DENY


def test_sourceref_carries_version_and_provenance() -> None:
    ref = SourceRef(
        ref_id="src_abc",
        workspace_id="ws-1",
        relpath="src/x.py",
        kind="code",
        version_digest=content_digest(b"x"),
        encoding="utf-8",
        trust="workspace",
    )
    assert ref.version_digest
    assert ref.recovery_status() == "available"
