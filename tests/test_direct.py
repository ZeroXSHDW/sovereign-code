"""Tests for single-shot file editing."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from sovereign_code.direct import (
    FileWrite,
    apply_writes,
    build_messages,
    parse_blocks,
    relevant_files,
    resolve_target,
    undo_writes,
)


def test_parses_strict_blocks() -> None:
    text = "<<<FILE: a.py>>>\nprint(1)\n<<<END>>>\n<<<FILE: b/c.py>>>\nx = 2\n<<<END>>>"
    assert parse_blocks(text) == [
        FileWrite("a.py", "print(1)\n"),
        FileWrite("b/c.py", "x = 2\n"),
    ]


def test_parses_block_without_closing_marker() -> None:
    text = "<<<FILE: a.py>>>\nprint(1)\n"
    assert parse_blocks(text) == [FileWrite("a.py", "print(1)\n")]


def test_no_blocks_returns_empty() -> None:
    assert parse_blocks("I could not do that.") == []


def test_paths_cannot_escape_the_project(tmp_path: Path) -> None:
    assert resolve_target(tmp_path, "../etc/passwd") is None
    assert resolve_target(tmp_path, "/etc/passwd") is None
    assert resolve_target(tmp_path, "a/../../b") is None
    assert resolve_target(tmp_path, "./ok.py") == (tmp_path / "ok.py").resolve()


def test_resolve_target_with_leading_dots(tmp_path: Path) -> None:
    # Paths with leading dots that don't escape should resolve correctly
    result = resolve_target(tmp_path, "./ok.py")
    assert result == (tmp_path / "ok.py").resolve()


def test_resolve_target_escaping_with_leading_dot_slash(tmp_path: Path) -> None:
    # Ensure that "./../etc/passwd" is properly rejected
    assert resolve_target(tmp_path, "./../etc/passwd") is None


def test_resolve_target_relative_path_without_dot(tmp_path: Path) -> None:
    # A simple relative path within the project should resolve
    result = resolve_target(tmp_path, "ok.py")
    assert result == (tmp_path / "ok.py").resolve()


def test_resolve_target_nested_relative_path(tmp_path: Path) -> None:
    # Nested relative path that stays within project
    (tmp_path / "sub").mkdir()
    result = resolve_target(tmp_path, "sub/ok.py")
    assert result == (tmp_path / "sub" / "ok.py").resolve()


def test_resolve_target_path_with_dot_in_name(tmp_path: Path) -> None:
    # A path with a dot in the name (not at start) should work
    (tmp_path / "file.with.dots.py").write_text("x = 1\n", encoding="utf-8")
    result = resolve_target(tmp_path, "file.with.dots.py")
    assert result == (tmp_path / "file.with.dots.py").resolve()


def test_apply_writes_writes_and_rejects(tmp_path: Path) -> None:
    written, rejected = apply_writes(
        tmp_path,
        [FileWrite("pkg/mod.py", "value = 1\n"), FileWrite("../evil.py", "boom\n")],
    )
    assert written == ["pkg/mod.py"]
    assert rejected == ["../evil.py"]
    assert (tmp_path / "pkg" / "mod.py").read_text() == "value = 1\n"
    assert not (tmp_path.parent / "evil.py").exists()


def test_relevant_files_prefers_mentioned_names(tmp_path: Path) -> None:
    (tmp_path / "target.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("y = 2\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "junk.py").write_text("z", encoding="utf-8")

    picked = relevant_files(tmp_path, "change target.py please")
    assert "target.py" in picked
    assert ".git/junk.py" not in picked


def test_messages_include_the_format_and_the_failure() -> None:
    messages = build_messages("do it", "plan", {"a.py": "x = 1\n"}, "1 failed")
    blob = "\n".join(message["content"] for message in messages)
    assert "<<<FILE:" in blob
    assert "1 failed" in blob
    assert "a.py" in blob


def test_messages_without_files_or_failure() -> None:
    messages = build_messages("do it", "plan", {})
    blob = "\n".join(message["content"] for message in messages)
    assert "Current files:" not in blob
    assert "failed" not in blob
    assert "<<<FILE:" in blob  # the format contract is still stated


def test_apply_writes_restores_on_a_partial_failure(tmp_path: Path, monkeypatch) -> None:
    """A write that fails mid-batch must roll back the files already written."""
    # First target writes fine; the second fails, so the first is restored.
    (tmp_path / "keep.py").write_text("original\n", encoding="utf-8")
    real_write = Path.write_text

    def failing_write(self, content, *args, **kwargs):
        if self.name == "boom.py":
            raise OSError("disk full")
        return real_write(self, content, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_write)
    with pytest.raises(OSError, match="disk full"):
        apply_writes(
            tmp_path,
            [FileWrite("keep.py", "changed\n"), FileWrite("boom.py", "x\n")],
        )
    # The already-written file was rolled back to its original content.
    assert (tmp_path / "keep.py").read_text(encoding="utf-8") == "original\n"


def test_undo_writes_restores_the_journal(tmp_path: Path) -> None:
    apply_writes(tmp_path, [FileWrite("a.py", "new\n")])
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "new\n"

    restored = undo_writes(tmp_path)
    assert restored == ["a.py"]
    # The original file did not exist, so undo removes it again.
    assert not (tmp_path / "a.py").exists()


def test_undo_writes_restores_an_overwritten_file(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("before\n", encoding="utf-8")
    apply_writes(tmp_path, [FileWrite("a.py", "after\n")])
    assert undo_writes(tmp_path) == ["a.py"]
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "before\n"


def test_undo_with_no_journal_is_a_noop(tmp_path: Path) -> None:
    assert undo_writes(tmp_path) == []


def test_undo_restores_a_binary_file_as_bytes(tmp_path: Path) -> None:
    """A non-UTF-8 file is backed up as bytes, so undo does not delete it."""
    before = b"\x00\x01\x02\xffbinary"
    (tmp_path / "bin.dat").write_bytes(before)
    # apply_writes only writes text targets, so poison the journal directly.
    journal = {
        "written": ["bin.dat"],
        "backups": {"bin.dat": {"binary": base64.b64encode(before).decode("ascii")}},
    }
    (tmp_path / ".sovereign-undo.json").write_text(json.dumps(journal), encoding="utf-8")

    assert undo_writes(tmp_path) == ["bin.dat"]
    assert (tmp_path / "bin.dat").read_bytes() == before


def test_undo_keeps_the_journal_when_a_restore_fails(tmp_path, monkeypatch) -> None:
    (tmp_path / "a.py").write_text("before\n", encoding="utf-8")
    apply_writes(tmp_path, [FileWrite("a.py", "after\n")])
    journal_path = tmp_path / ".sovereign-undo.json"

    with monkeypatch.context() as mocked:
        mocked.setattr(
            "sovereign_code.direct._restore_backup",
            lambda *_args: (_ for _ in ()).throw(OSError("disk full")),
        )
        assert undo_writes(tmp_path) == []
        assert journal_path.is_file()

    assert undo_writes(tmp_path) == ["a.py"]
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "before\n"
    assert not journal_path.exists()


def test_apply_writes_rejects_a_file_without_a_usable_backup(tmp_path, monkeypatch) -> None:
    target = tmp_path / "a.py"
    target.write_text("before\n", encoding="utf-8")
    monkeypatch.setattr(
        "sovereign_code.direct._capture_backup", lambda _target: {"unreadable": True}
    )

    written, rejected = apply_writes(tmp_path, [FileWrite("a.py", "after\n")])

    assert written == []
    assert rejected == ["a.py"]
    assert target.read_text(encoding="utf-8") == "before\n"
    assert not (tmp_path / ".sovereign-undo.json").exists()


def test_apply_writes_rolls_back_when_the_journal_cannot_be_written(tmp_path, monkeypatch) -> None:
    target = tmp_path / "a.py"
    target.write_text("before\n", encoding="utf-8")
    real_write = Path.write_text

    def failing_write(self, content, *args, **kwargs):
        if self.name == ".sovereign-undo.json":
            raise OSError("journal is read-only")
        return real_write(self, content, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_write)
    with pytest.raises(OSError, match="journal is read-only"):
        apply_writes(tmp_path, [FileWrite("a.py", "after\n")])

    assert target.read_text(encoding="utf-8") == "before\n"
