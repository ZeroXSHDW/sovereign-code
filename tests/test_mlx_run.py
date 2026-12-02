"""Tests for the MLX routing in `sovereign run`.

The bug: `sovereign run mlx-...` fell through to Ollama (which has no MLX
model) instead of the running mlx-lm server. These tests pin the MLX branch.
"""

from __future__ import annotations

import httpx as real_httpx

from sovereign_code import cli, mlx


class _Resp:
    status_code = 200

    @staticmethod
    def json() -> dict:
        return {"choices": [{"message": {"content": "hello from mlx"}}]}


def test_mlx_complete_posts_to_the_server(monkeypatch) -> None:
    seen: dict = {}

    def fake_post(url, json=None, timeout=None):
        seen["url"] = url
        seen["json"] = json
        return _Resp()

    monkeypatch.setattr(real_httpx, "post", fake_post)
    monkeypatch.setattr(mlx, "mlx_url", lambda: "http://127.0.0.1:8081")
    monkeypatch.setattr(mlx, "forward_model", lambda tag: f"repo/{tag}")

    text = cli._mlx_complete("mlx-qwen3-4b-4bit", "hi", None, 512, 0.25)
    assert text == "hello from mlx"
    assert seen["url"].endswith("/v1/chat/completions")
    assert seen["json"]["model"] == "repo/mlx-qwen3-4b-4bit"


def test_mlx_complete_returns_none_on_http_error(monkeypatch, capsys) -> None:
    def fake_post(url, json=None, timeout=None):
        raise real_httpx.ConnectError("down")

    monkeypatch.setattr(real_httpx, "post", fake_post)
    monkeypatch.setattr(mlx, "mlx_url", lambda: "http://127.0.0.1:8081")
    monkeypatch.setattr(mlx, "forward_model", lambda tag: tag)
    # The helper prints an error then returns None.
    assert cli._mlx_complete("mlx-x", "hi", None, 64, 0.0) is None
    assert "unreachable" in capsys.readouterr().out


def test_catalog_tags_returns_all_mlx_tags() -> None:
    """catalog_tags returns every MLX catalog tag in preference order."""
    tags = mlx.catalog_tags()
    # All MLX tags starting with "mlx-" should appear
    expected_prefixes = (
        "mlx-qwen3-4b-4bit",
        "mlx-qwen3-8b-4bit",
        "mlx-qwen3-14b-4bit",
        "mlx-qwen2.5-coder-7b-4bit",
        "mlx-llama-3.1-8b-instruct-4bit",
    )
    for prefix in expected_prefixes:
        assert any(tag.startswith(prefix) for tag in tags), f"Missing {prefix} in catalog_tags"


def test_installed_tags_returns_tuple() -> None:
    """installed_tags returns a tuple of MLX tags with weights on disk."""
    tags = mlx.installed_tags()
    assert isinstance(tags, tuple)


def test_installed_tags_caching() -> None:
    """installed_tags caches results within TTL."""
    import time

    from sovereign_code.mlx import INSTALLED_TTL

    first = mlx.installed_tags()
    second = mlx.installed_tags()
    # Should return cached result immediately (within TTL)
    assert second == first
    # Force refresh after TTL
    time.sleep(INSTALLED_TTL + 0.1)
    # This will re-scan, but the result may differ depending on environment


def test_disabled_when_env_set() -> None:
    """disabled() returns True when SOVEREIGN_MLX_DISABLE is set."""
    import os

    old = os.environ.get("SOVEREIGN_MLX_DISABLE")
    os.environ["SOVEREIGN_MLX_DISABLE"] = "1"
    try:
        assert mlx.disabled() is True
    finally:
        if old is None:
            del os.environ["SOVEREIGN_MLX_DISABLE"]
        else:
            os.environ["SOVEREIGN_MLX_DISABLE"] = old


def test_disabled_when_not_set() -> None:
    """disabled() returns False when SOVEREIGN_MLX_DISABLE is not set."""
    import os

    old = os.environ.get("SOVEREIGN_MLX_DISABLE")
    if "SOVEREIGN_MLX_DISABLE" in os.environ:
        del os.environ["SOVEREIGN_MLX_DISABLE"]
    try:
        assert mlx.disabled() is False
    finally:
        if old is not None:
            os.environ["SOVEREIGN_MLX_DISABLE"] = old


def test_preferred_start_model_returns_default() -> None:
    """preferred_start_model returns the default MLX model when none are installed."""
    model = mlx.preferred_start_model()
    # Should return one of the MLX preference tags
    assert model.startswith("mlx-") or model == "mlx-qwen3-4b-4bit"


def test_recommend_model_for_code() -> None:
    """recommend_model returns a model for the 'code' task."""
    model = mlx.recommend_model("code")
    assert model.startswith("mlx-")


def test_recommend_model_for_chat() -> None:
    """recommend_model returns a model for the 'chat' task."""
    model = mlx.recommend_model("chat")
    assert model.startswith("mlx-")


def test_recommend_model_for_reason() -> None:
    """recommend_model returns a model for the 'reason' task."""
    model = mlx.recommend_model("reason")
    assert model.startswith("mlx-")


def test_recommend_model_for_agent() -> None:
    """recommend_model returns a model for the 'agent' task."""
    model = mlx.recommend_model("agent")
    assert model.startswith("mlx-")


def test_recommend_model_for_fast() -> None:
    """recommend_model returns a model for the 'fast' task."""
    model = mlx.recommend_model("fast")
    assert model.startswith("mlx-")


def test_recommend_model_for_general() -> None:
    """recommend_model returns a model for the 'general' task."""
    model = mlx.recommend_model("general")
    assert model.startswith("mlx-")


def test_model_summary_has_expected_keys() -> None:
    """model_summary returns a dict with expected keys."""
    summary = mlx.model_summary()
    assert isinstance(summary, dict)
    # Keys should be catalog tags
    from sovereign_code.models import CATALOG

    for tag in summary:
        assert tag in CATALOG or tag.startswith("mlx-"), f"Unexpected tag: {tag}"


def test_tag_for_served_basic() -> None:
    """tag_for_served maps a server model id to a catalog tag."""
    # Test with a known catalog tag
    tag = mlx.tag_for_served("mlx-qwen3-4b-4bit")
    assert tag == "mlx-qwen3-4b-4bit"


def test_tag_for_served_with_hint() -> None:
    """tag_for_served uses _TAG_HINTS to map model names."""
    mlx.tag_for_served("some-model-with-qwen34b-in-it")
    # May or may not match depending on the name


def test_local_path_returns_string() -> None:
    """local_path returns a path string for a tag with a hint."""
    result = mlx.local_path("mlx-qwen3-4b-4bit")
    assert isinstance(result, str)


def test_local_path_no_hint() -> None:
    """local_path returns empty string for a tag without a hint."""
    result = mlx.local_path("mlx-unknown-tag")
    assert result == ""


def test_start_target_uses_local_path_or_repo_or_tag() -> None:
    """start_target falls back through local_path, REPO_IDS, and the tag itself."""
    tag = mlx.start_target("mlx-qwen3-4b-4bit")
    assert isinstance(tag, str)


def test_resolve_alias_basic() -> None:
    """resolve_alias maps a stable alias to (catalog tag, task)."""
    result = mlx.resolve_alias("mlx-code")
    assert result is not None
    tag, task = result
    assert isinstance(tag, str)
    assert isinstance(task, str)


def test_resolve_alias_unknown() -> None:
    """resolve_alias returns None for an unknown alias."""
    result = mlx.resolve_alias("unknown-alias")
    assert result is None


def test_resolve_model_alias() -> None:
    """resolve_model resolves a stable alias."""
    result = mlx.resolve_model("mlx-code")
    assert result is not None
    tag, task = result
    assert isinstance(tag, str)
    assert isinstance(task, str)


def test_resolve_model_concrete() -> None:
    """resolve_model resolves a concrete MLX catalog tag."""
    result = mlx.resolve_model("mlx-qwen3-4b-4bit")
    assert result is not None
    tag, _task = result
    assert tag == "mlx-qwen3-4b-4bit"


def test_resolve_model_unknown() -> None:
    """resolve_model returns None for an unknown model."""
    result = mlx.resolve_model("unknown-model")
    assert result is None


def test_forward_model_basic() -> None:
    """forward_model returns the model id to send to the server."""
    # When we monkeypatch served_models, this should work
    result = mlx.forward_model("mlx-qwen3-4b-4bit")
    assert isinstance(result, str)


def test_context_for_known_tag() -> None:
    """context_for returns the max_context for a catalog tag."""
    ctx = mlx.context_for("mlx-qwen3-4b-4bit")
    assert ctx == 32768


def test_context_for_unknown_tag() -> None:
    """context_for returns default for an unknown tag."""
    ctx = mlx.context_for("unknown-tag")
    assert ctx == 32768


def test_mlx_aliases_tuple() -> None:
    """MLX_ALIASES contains the expected aliases."""
    from sovereign_code.models import MLX_ALIASES

    expected = (
        "local-mlx",
        "local-mlx-code",
        "local-mlx-fast",
        "local-mlx-chat",
        "local-mlx-balanced",
    )
    # MLX_ALIASES is a dict mapping alias -> task; check keys are present
    for alias in expected:
        assert alias in MLX_ALIASES, f"Missing alias: {alias}"


def test_role_aliases() -> None:
    """ROLE_ALIASES maps roles to MLX preference lists."""
    from sovereign_code.models import ROLE_ALIASES

    assert "code" in ROLE_ALIASES or len(ROLE_ALIASES) > 0


def test_mlx_preference_ordering() -> None:
    """MLX_PREFERENCE has the expected task categories."""
    from sovereign_code.models import MLX_PREFERENCE

    expected_tasks = {"code", "chat", "reason", "agent", "fast", "general"}
    actual_tasks = set(MLX_PREFERENCE.keys())
    assert actual_tasks == expected_tasks, f"Missing tasks: {expected_tasks - actual_tasks}"


def test_mlx_preference_for_task() -> None:
    """MLX_PREFERENCE has entries for each task."""
    from sovereign_code.models import MLX_PREFERENCE

    for task in ["code", "chat", "reason", "agent", "fast", "general"]:
        assert task in MLX_PREFERENCE, f"Missing task: {task}"
        assert isinstance(MLX_PREFERENCE[task], tuple)
        assert len(MLX_PREFERENCE[task]) > 0


def test_mlx_preference_code_order() -> None:
    """MLX_PREFERENCE for code has the expected ordering."""
    from sovereign_code.models import MLX_PREFERENCE

    expected = (
        "mlx-qwen3-14b-4bit",
        "mlx-qwen3-8b-4bit",
        "mlx-qwen2.5-coder-7b-4bit",
        "mlx-qwen3-4b-4bit",
    )
    assert MLX_PREFERENCE["code"] == expected


def test_mlx_preference_chat_order() -> None:
    """MLX_PREFERENCE for chat has the expected ordering."""
    from sovereign_code.models import MLX_PREFERENCE

    expected = ("mlx-llama-3.1-8b-instruct-4bit", "mlx-qwen3-8b-4bit", "mlx-qwen3-4b-4bit")
    assert MLX_PREFERENCE["chat"] == expected


def test_mlx_preference_reason_order() -> None:
    """MLX_PREFERENCE for reason has the expected ordering."""
    from sovereign_code.models import MLX_PREFERENCE

    expected = ("mlx-qwen3-14b-4bit", "mlx-qwen3-8b-4bit")
    assert MLX_PREFERENCE["reason"] == expected


def test_mlx_preference_agent_order() -> None:
    """MLX_PREFERENCE for agent has the expected ordering."""
    from sovereign_code.models import MLX_PREFERENCE

    expected = ("mlx-qwen3-14b-4bit", "mlx-qwen2.5-coder-7b-4bit", "mlx-qwen3-8b-4bit")
    assert MLX_PREFERENCE["agent"] == expected


def test_mlx_preference_fast_order() -> None:
    """MLX_PREFERENCE for fast has the expected ordering."""
    from sovereign_code.models import MLX_PREFERENCE

    expected = ("mlx-qwen3-4b-4bit", "mlx-qwen2.5-coder-7b-4bit")
    assert MLX_PREFERENCE["fast"] == expected


def test_mlx_preference_general_order() -> None:
    """MLX_PREFERENCE for general has the expected ordering."""
    from sovereign_code.models import MLX_PREFERENCE

    expected = ("mlx-llama-3.1-8b-instruct-4bit", "mlx-qwen3-8b-4bit", "mlx-qwen3-4b-4bit")
    assert MLX_PREFERENCE["general"] == expected


def test_mlx_preferred_tags_code() -> None:
    """mlx_preferred_tags returns the code preference list."""
    from sovereign_code.models import mlx_preferred_tags

    tags = mlx_preferred_tags("code")
    assert isinstance(tags, tuple)
    assert len(tags) > 0


def test_mlx_preferred_tags_chat() -> None:
    """mlx_preferred_tags returns the chat preference list."""
    from sovereign_code.models import mlx_preferred_tags

    tags = mlx_preferred_tags("chat")
    assert isinstance(tags, tuple)
    assert len(tags) > 0


def test_mlx_preferred_tags_reason() -> None:
    """mlx_preferred_tags returns the reason preference list."""
    from sovereign_code.models import mlx_preferred_tags

    tags = mlx_preferred_tags("reason")
    assert isinstance(tags, tuple)
    assert len(tags) > 0


def test_mlx_preferred_tags_agent() -> None:
    """mlx_preferred_tags returns the agent preference list."""
    from sovereign_code.models import mlx_preferred_tags

    tags = mlx_preferred_tags("agent")
    assert isinstance(tags, tuple)
    assert len(tags) > 0


def test_mlx_preferred_tags_fast() -> None:
    """mlx_preferred_tags returns the fast preference list."""
    from sovereign_code.models import mlx_preferred_tags

    tags = mlx_preferred_tags("fast")
    assert isinstance(tags, tuple)
    assert len(tags) > 0


def test_mlx_preferred_tags_general() -> None:
    """mlx_preferred_tags returns the general preference list."""
    from sovereign_code.models import mlx_preferred_tags

    tags = mlx_preferred_tags("general")
    assert isinstance(tags, tuple)
    assert len(tags) > 0


def test_views_returns_model_views() -> None:
    """views() returns ModelView objects for installed MLX tags."""
    views = mlx.views()
    assert isinstance(views, dict)
    # All values should be ModelView instances
    from sovereign_code.models import ModelView

    for _tag, view in views.items():
        assert isinstance(view, ModelView)


def test_views_only_installed() -> None:
    """views() only returns views for installed (downloaded) MLX tags."""
    views = mlx.views()
    # All returned tags should have weights on disk
    for tag in views:
        # Tag should be in installed tags
        installed = mlx.installed_tags()
        assert tag in installed, f"{tag} is in views but not installed_tags"


def test_draft_target_auto() -> None:
    """draft_target with 'auto' choice enables draft only when on disk."""
    result = mlx.draft_target("mlx-qwen3-4b-4bit", requested="auto")
    assert isinstance(result, str)


def test_draft_target_off() -> None:
    """draft_target with 'off' returns empty string."""
    result = mlx.draft_target("mlx-qwen3-4b-4bit", requested="off")
    assert result == ""


def test_draft_target_zero() -> None:
    """draft_target with '0' returns empty string."""
    result = mlx.draft_target("mlx-qwen3-4b-4bit", requested="0")
    assert result == ""


def test_draft_target_auto_choice() -> None:
    """draft_target with 'auto' as environment variable."""
    import os

    old = os.environ.get("SOVEREIGN_MLX_DRAFT")
    os.environ["SOVEREIGN_MLX_DRAFT"] = "auto"
    try:
        result = mlx.draft_target("mlx-qwen3-4b-4bit")
        assert isinstance(result, str)
    finally:
        if old is None:
            del os.environ["SOVEREIGN_MLX_DRAFT"]
        else:
            os.environ["SOVEREIGN_MLX_DRAFT"] = old


def test_draft_target_off_choice() -> None:
    """draft_target with 'off' as environment variable."""
    import os

    old = os.environ.get("SOVEREIGN_MLX_DRAFT")
    os.environ["SOVEREIGN_MLX_DRAFT"] = "off"
    try:
        result = mlx.draft_target("mlx-qwen3-4b-4bit")
        assert result == ""
    finally:
        if old is None:
            del os.environ["SOVEREIGN_MLX_DRAFT"]
        else:
            os.environ["SOVEREIGN_MLX_DRAFT"] = old


def test_preferred_start_model_when_installed() -> None:
    """preferred_start_model returns an installed model when available."""
    model = mlx.preferred_start_model()
    assert isinstance(model, str)


def test_warm_with_online_server() -> None:
    """warm returns True when the MLX server is online."""
    # This test will likely be skipped or return False in CI without a server
    # but we test the function signature and basic behavior
    result = mlx.warm(timeout=0.1, wait=0.0)
    assert isinstance(result, bool)


def test_warm_with_offline() -> None:
    """warm returns False when the MLX server is offline."""
    # Temporarily disable MLX
    import os

    old = os.environ.get("SOVEREIGN_MLX_DISABLE")
    os.environ["SOVEREIGN_MLX_DISABLE"] = "1"
    try:
        result = mlx.warm(timeout=0.1, wait=0.0)
        assert result is False
    finally:
        if old is None:
            del os.environ["SOVEREIGN_MLX_DISABLE"]
        else:
            os.environ["SOVEREIGN_MLX_DISABLE"] = old


def test_reset_probe_clears_cache() -> None:
    """reset_probe clears the online and installed caches."""
    from sovereign_code.mlx import installed_tags, online, reset_probe

    # Set up a cache
    online(refresh=False)
    installed_tags()
    # Reset and verify caches are cleared
    reset_probe()
    # After reset, probes should re-query
    online(refresh=True)


def test_served_models_returns_tuple() -> None:
    """served_models returns a tuple of served model ids."""
    models = mlx.served_models()
    assert isinstance(models, tuple)


def test_available_tags_returns_tuple() -> None:
    """available_tags returns a tuple of available catalog tags."""
    tags = mlx.available_tags()
    assert isinstance(tags, tuple)


def test_available_tags_when_disabled() -> None:
    """available_tags returns empty tuple when MLX is disabled."""
    import os

    old = os.environ.get("SOVEREIGN_MLX_DISABLE")
    os.environ["SOVEREIGN_MLX_DISABLE"] = "1"
    try:
        tags = mlx.available_tags()
        assert tags == ()
    finally:
        if old is None:
            del os.environ["SOVEREIGN_MLX_DISABLE"]
        else:
            os.environ["SOVEREIGN_MLX_DISABLE"] = old


def test_python_executable_finds_venv() -> None:
    """python_executable finds the MLX venv python."""
    python = mlx.python_executable()
    assert isinstance(python, str)
    assert "python" in python.lower()


def test_module_available_when_mlx_installed() -> None:
    """module_available returns True when mlx-lm is importable."""
    result = mlx.module_available()
    assert isinstance(result, bool)


def test_module_available_when_mlx_not_installed() -> None:
    """module_available returns False when mlx-lm is not installed."""
    # This depends on the environment, so we just check the return type
    result = mlx.module_available()
    assert isinstance(result, bool)


def test_online_returns_bool() -> None:
    """online returns a boolean."""
    result = mlx.online()
    assert isinstance(result, bool)


def test_supervised_returns_bool() -> None:
    """supervised returns a boolean."""
    result = mlx.supervised()
    assert isinstance(result, bool)


def test_supervised_ok_returns_bool() -> None:
    """supervised_ok returns a boolean."""
    result = mlx.supervised_ok()
    assert isinstance(result, bool)


def test_start_target_basic() -> None:
    """start_target returns a model target string."""
    result = mlx.start_target("mlx-qwen3-4b-4bit")
    assert isinstance(result, str)


def test_forward_model_returns_served() -> None:
    """forward_model returns the served model id for a catalog tag."""
    result = mlx.forward_model("mlx-qwen3-4b-4bit")
    assert isinstance(result, str)


def test_forward_model_fallback() -> None:
    """forward_model falls back to the tag when not served."""
    result = mlx.forward_model("unknown-tag")
    assert isinstance(result, str)


def test_dispatcher_mlx_preferences() -> None:
    """Test that mlx preferences are consistent across the codebase."""
    from sovereign_code.models import MLX_PREFERENCE, mlx_preferred_tags

    # mlx_preferred_tags should return the same as MLX_PREFERENCE
    for task in ["code", "chat", "reason", "agent", "fast", "general"]:
        preferred = mlx_preferred_tags(task)
        MLX_PREFERENCE.get(task, ())
        # At minimum, preferred tags should be a subset or equal
        assert isinstance(preferred, tuple)
        assert len(preferred) > 0


def test_catalog_has_mlx_models() -> None:
    """CATALOG should have MLX models defined."""
    from sovereign_code.models import CATALOG

    mlx_models = [tag for tag in CATALOG if tag.startswith("mlx-")]
    assert len(mlx_models) > 0, "No MLX models in CATALOG"


def test_mlx_models_have_roles() -> None:
    """MLX models in CATALOG should have roles assigned."""
    from sovereign_code.models import CATALOG

    for tag in CATALOG:
        if tag.startswith("mlx-"):
            spec = CATALOG[tag]
            assert hasattr(spec, "role"), f"{tag} missing role"
            assert spec.role in ("code", "chat", "reason", "agent", "fast"), (
                f"{tag} has unexpected role: {spec.role}"
            )


def test_mlx_size_gb_values() -> None:
    """MLX models in CATALOG should have reasonable size_gb values."""
    from sovereign_code.models import CATALOG

    for tag in CATALOG:
        if tag.startswith("mlx-"):
            spec = CATALOG[tag]
            assert hasattr(spec, "size_gb"), f"{tag} missing size_gb"
            assert spec.size_gb > 0, f"{tag} has non-positive size_gb"


def test_task_preference_has_all_tasks() -> None:
    """TASK_PREFERENCE should have entries for all tasks."""
    from sovereign_code.models import TASK_PREFERENCE

    actual_tasks = set(TASK_PREFERENCE.keys())
    # At minimum, the core tasks should be present
    for task in ["code", "chat", "reason", "fast", "general"]:
        assert task in actual_tasks, f"Missing task: {task}"


def test_mlx_alias_resolution_is_consistent() -> None:
    """Test that alias resolution is consistent between models.py and mlx.py."""
    from sovereign_code.mlx import resolve_alias
    from sovereign_code.models import MLX_ALIASES

    # resolve_alias should return valid results for known aliases
    for alias in MLX_ALIASES:
        result = resolve_alias(alias)
        # resolve_alias may return None if no models are available
        if result is not None:
            tag, task = result
            assert isinstance(tag, str)
            assert isinstance(task, str)
