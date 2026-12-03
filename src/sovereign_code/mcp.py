"""A small MCP server exposing Sovereign Code to desktop AI clients.

ChatGPT's desktop app, Claude Desktop, Claude Code, Codex, and OpenCode all
speak the Model Context Protocol. This server gives them the parts that are
otherwise stuck behind the CLI: the live model catalog, the strongest model for
a task, the curated skills, project memory, gateway completions, and the
project's own checks.

Transport is stdio with newline-delimited JSON-RPC 2.0 (the MCP stdio spec).
Nothing is written to stdout except protocol messages.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import __version__
from .diagnostics import note
from .domains import DOMAINS

PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = frozenset({"2024-11-05", "2025-03-26", "2025-06-18"})

# A single skill can be a full workflow document. Bulk loading is capped so a
# broad query cannot return tens of megabytes to a client in one tool result.
MAX_BULK_SKILLS = 100
MAX_SKILL_BODY_CHARS = 20_000


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, indent=2, default=str)


_COMPUTER_LOCK = threading.Lock()

_MAX_OUTPUT = 200_000

# Commands that can destroy the machine or lock the user out. The MCP server is
# deliberately powerful, so the few irreversible operations are fenced off.
# The rm branch matches a recursive rm aimed at the root, the home tree, a
# glob, a dot path, or a system directory: a deny-list limited to the literal
# "/" was trivially bypassed by "rm -rf ~/Documents" or "rm -rf /etc".
# Flags may be short (-rf), split (-r -f), or long (--no-preserve-root); the
# target is what decides.
_DENY_COMMAND = re.compile(
    r"rm\s+(?:-{1,2}[a-z-]*[rf][a-z-]*\s+)+"
    r"(?:~[^\s]*|\$HOME[^\s]*|\*|\.{1,2}(?:\s|$|/)"
    r"|/(?:\s|$)|/\*(?:\s|$)"
    r"|/(?:etc|usr|bin|sbin|var|boot|opt|dev|System|Library|Applications|Volumes|private)\b[^\s]*)|"
    r"find\s+(?:/|~)\s+.*(?:-delete|-exec\s+rm)|"
    r"chmod\s+-R\s+0{3}(?:\s|$)|"
    r"launchctl\s+(?:unload|remove|disable)\b|"
    r"mkfs(\.|\s)|"
    r"diskutil\s+(erase|partition|reformat)|"
    r"(shutdown|reboot|halt)\s|"
    r"dd\s+.*of=/dev/|"
    r":\(\)\s*\{|"
    r">\s*/dev/(disk|sd|nvme)",
    re.IGNORECASE,
)


def _denied_command(command: str) -> bool:
    """True when the command matches a deny-listed destructive pattern.

    The regex itself already handles ``~`` and ``$HOME`` prefixes. The function
    exists so callers can use it without calling ``_DENY_COMMAND.search``
    directly; no further normalization is applied (absolute paths stay as-is
    so that common dev commands like ``rm -rf /my/project`` stay allowed).
    """
    return bool(_DENY_COMMAND.search(command))


def _computer_enabled() -> bool:
    value = os.environ.get("SOVEREIGN_MCP_COMPUTER", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _ensure_computer() -> None:
    if not _computer_enabled():
        raise ValueError("computer control is disabled; set SOVEREIGN_MCP_COMPUTER=1 to enable it")


def _truncate(text: str, limit: int = _MAX_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... (truncated, {len(text) - limit} more bytes)"


_SENSITIVE_NAMES = frozenset(
    {"cloud.env", "auth.json", ".env", ".netrc", ".npmrc", ".pypirc", "credentials"}
)
_SENSITIVE_NAME_PREFIXES = (".env.", "id_rsa", "id_ecdsa", "id_ed25519", "id_dsa")
_SENSITIVE_DIRS = frozenset({".ssh", ".gnupg", ".aws", ".codex", ".claude", "Keychains"})


def _refuse_sensitive(path: str | Path) -> Path:
    """Resolve the path (following symlinks) and refuse credential files."""
    resolved = Path(path).expanduser().resolve()
    name = resolved.name
    if (
        name in _SENSITIVE_NAMES
        or name.startswith(_SENSITIVE_NAME_PREFIXES)
        or _SENSITIVE_DIRS.intersection(resolved.parts)
    ):
        raise ValueError(f"refused: {resolved} can hold credentials")
    return resolved


def _workspace_path(value: str) -> Path:
    """Resolve a path that must live under an allowed workspace root."""
    from .config import Settings

    target = Path(value or ".").expanduser().resolve()
    roots = [Path.cwd().resolve()]
    env_root = os.environ.get("SOVEREIGN_WORKSPACE")
    if env_root:
        roots.append(Path(env_root).expanduser().resolve())
    try:
        roots.append(Path(Settings.load().workspace).expanduser().resolve())
    except Exception as exc:
        note("workspace-root", exc)
    if not any(target == root or root in target.parents for root in roots):
        allowed = ", ".join(str(root) for root in roots)
        raise ValueError(f"refused: {target} is outside the workspace ({allowed})")
    _refuse_sensitive(target)
    return target


def _audit(kind: str, **data: Any) -> None:
    """Append one local, private record of a computer action."""
    from .config import LOCAL_AI_ROOT
    from .safefile import ensure_private_dir, open_private

    folder = LOCAL_AI_ROOT / "data" / "computer"
    ensure_private_dir(folder)
    path = folder / "audit.jsonl"
    record = {"ts": time.time(), "kind": kind, **data}
    with _COMPUTER_LOCK:
        with open_private(path, "a") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _tool(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required or [],
        },
    }


TOOLS: list[dict[str, Any]] = [
    _tool(
        "list_models",
        "List installed local models and every name a client may ask for.",
        {},
    ),
    _tool(
        "best_model",
        "Return the strongest installed model and context window for a task or domain. "
        "Use domain names (legal, coder, vision, finance, forensics, agentic) when you "
        "want the router to pick the right specialist model.",
        {
            "task": {
                "type": "string",
                "enum": [
                    "code",
                    "chat",
                    "reason",
                    "vision",
                    "fast",
                    "agent",
                    "coder",
                    "legal",
                    "finance",
                    "forensics",
                    "image",
                    "agentic",
                ],
                "default": "code",
            }
        },
    ),
    _tool(
        "list_skills",
        "List curated skills, or search all 22k library skills with a query.",
        {"query": {"type": "string"}},
    ),
    _tool(
        "skills_for_task",
        "Rank skills for a task and return compact cards (name, category, tokens, "
        "risk) plus a suggested playbook. Does not load skill bodies.",
        {
            "task": {"type": "string"},
            "limit": {"type": "integer", "default": 8},
            "max_tokens": {"type": "integer", "default": 3000},
        },
        ["task"],
    ),
    _tool(
        "get_skill",
        "Return one skill's full Markdown body.",
        {"name": {"type": "string"}},
        ["name"],
    ),
    _tool(
        "load_skills",
        "Load several skill bodies in one call, by name and/or search query. "
        "Enforces a token budget so several large skills cannot swallow the "
        "context window.",
        {
            "names": {"type": "array", "items": {"type": "string"}},
            "query": {"type": "string"},
            "limit": {"type": "integer", "default": 10},
            "max_tokens": {"type": "integer", "default": 8000},
        },
    ),
    _tool(
        "repo_map",
        "Outline a project: languages, every source file, and its classes and "
        "functions with line numbers. Call this first when working in an unfamiliar "
        "repository; it is far cheaper than listing directories.",
        {
            "path": {"type": "string", "default": "."},
            "max_files": {"type": "integer", "default": 600},
            "max_tokens": {"type": "integer", "default": 4000},
        },
    ),
    _tool(
        "repo_search",
        "Search every source file for a term or regular expression and return "
        "path:line matches. Use it to find a symbol, an error message or a config key "
        "without reading whole files.",
        {
            "path": {"type": "string", "default": "."},
            "query": {"type": "string"},
            "regex": {"type": "boolean", "default": False},
            "glob": {"type": "string"},
            "limit": {"type": "integer", "default": 100},
            "code_only": {"type": "boolean", "default": True},
        },
        ["query"],
    ),
    _tool(
        "repo_read",
        "Read numbered lines from one file. Use the line numbers from repo_search or "
        "repo_map to read only the region you need.",
        {
            "path": {"type": "string"},
            "start": {"type": "integer", "default": 1},
            "end": {"type": "integer", "default": 300},
        },
        ["path"],
    ),
    _tool(
        "pdf_read",
        "Read a PDF: extract text, OCR scanned pages, and optionally render page images.",
        {
            "path": {"type": "string"},
            "ocr": {"type": "string", "default": "auto"},
            "dpi": {"type": "integer", "default": 200},
            "render_images": {"type": "boolean", "default": False},
        },
        ["path"],
    ),
    _tool(
        "pdf_ocr",
        "OCR a PDF or image and return the extracted text.",
        {
            "path": {"type": "string"},
            "dpi": {"type": "integer", "default": 200},
            "lang": {"type": "string", "default": "eng"},
        },
        ["path"],
    ),
    _tool(
        "pdf_auto",
        "Auto-read a PDF from a local path or URL.",
        {
            "source": {"type": "string"},
            "dpi": {"type": "integer", "default": 200},
            "lang": {"type": "string", "default": "eng"},
        },
        ["source"],
    ),
    _tool(
        "pdf_tables",
        "Extract tables from a PDF as structured rows.",
        {
            "path": {"type": "string"},
        },
        ["path"],
    ),
    _tool(
        "pdf_figures",
        "Render a PDF's pages and return page images as base64.",
        {
            "path": {"type": "string"},
            "dpi": {"type": "integer", "default": 200},
            "max_pages": {"type": "integer", "default": 8},
        },
        ["path"],
    ),
    _tool(
        "repo_write",
        "Create or replace one file inside the workspace, atomically. Refuses to "
        "overwrite an existing file unless overwrite=true or expected_sha256 matches, "
        "so a stale model cannot clobber a newer edit.",
        {
            "path": {"type": "string"},
            "content": {"type": "string"},
            "overwrite": {"type": "boolean", "default": False},
            "expected_sha256": {"type": "string"},
        },
        ["path", "content"],
    ),
    _tool(
        "repo_edit",
        "Replace one exact string in a file. Refuses an ambiguous match unless "
        "replace_all=true. Set dry_run=true to see the unified diff first.",
        {
            "path": {"type": "string"},
            "old": {"type": "string"},
            "new": {"type": "string"},
            "replace_all": {"type": "boolean", "default": False},
            "dry_run": {"type": "boolean", "default": False},
        },
        ["path", "old", "new"],
    ),
    _tool(
        "repo_patch",
        "Apply a unified diff to one file inside the workspace. Every hunk must match "
        "or nothing is written.",
        {"path": {"type": "string"}, "patch": {"type": "string"}},
        ["path", "patch"],
    ),
    _tool(
        "list_packs",
        "List task packs (pentest, redteam, blueteam, soc, threatintel, "
        "vulnerability, risk, vendor, legal, compliance, forensics, finance) with "
        "their key, label, domain and summary.",
        {},
    ),
    _tool(
        "pack_profile",
        "Return one task pack's full profile: guardrails, steps, deliverables, "
        "model queries, and suggested skills.",
        {"key": {"type": "string"}},
        ["key"],
    ),
    _tool(
        "run_pack",
        "Run a task with a pack's full playbook. Loads the pack's guardrails, steps, "
        "deliverables and the bodies of its best-matching skills, then answers with "
        "the domain's specialist model. Keys include pentest, redteam, blueteam, soc, "
        "threatintel, vulnerability, risk, legal, compliance, forensics, vendor, finance.",
        {
            "key": {"type": "string"},
            "prompt": {"type": "string"},
            "model": {"type": "string", "default": ""},
            "max_tokens": {"type": "integer", "default": 1500},
        },
        ["key", "prompt"],
    ),
    _tool(
        "hf_status",
        "Report whether Hugging Face is authenticated (never the token), where the "
        "token, Hub cache, and downloads live, and whether the hf CLI is installed.",
        {},
    ),
    _tool(
        "search_hf_models",
        "Search Hugging Face Hub models. Public search works without a token; a token "
        "adds private and gated results. Use hf_model_info before downloading.",
        {
            "query": {"type": "string"},
            "limit": {"type": "integer", "default": 30},
            "gguf_only": {"type": "boolean", "default": False},
            "author": {"type": "string"},
            "sort": {
                "type": "string",
                "enum": ["downloads", "likes", "last_modified", "created_at", "trending_score"],
                "default": "downloads",
            },
        },
        ["query"],
    ),
    _tool(
        "hf_model_info",
        "Inspect one Hugging Face model: gated status, storage, GGUF metadata, and "
        "files. Set files=true to list every file.",
        {
            "repo_id": {"type": "string"},
            "files": {"type": "boolean", "default": False},
        },
        ["repo_id"],
    ),
    _tool(
        "search_hf_datasets",
        "Search Hugging Face Hub datasets. Results include licence, languages, "
        "formats, task, and size metadata. A token adds private and gated datasets.",
        {
            "query": {"type": "string"},
            "limit": {"type": "integer", "default": 30},
            "author": {"type": "string"},
            "sort": {
                "type": "string",
                "enum": ["downloads", "likes", "last_modified", "created_at", "trending_score"],
                "default": "downloads",
            },
        },
        ["query"],
    ),
    _tool(
        "hf_dataset_info",
        "Inspect one Hugging Face dataset: gated status, storage, licence, "
        "languages, formats, and files. Set files=true to list every file.",
        {
            "repo_id": {"type": "string"},
            "files": {"type": "boolean", "default": False},
        },
        ["repo_id"],
    ),
    _tool(
        "list_hf_local",
        "List Hugging Face repositories already on this Mac: downloaded models, "
        "downloaded datasets, and the shared Hub cache, with sizes and paths.",
        {
            "repo_type": {
                "type": "string",
                "enum": ["all", "model", "dataset"],
                "default": "all",
            }
        },
    ),
    _tool(
        "project_context",
        "Return the saved project memory and a short file index for a directory.",
        {"path": {"type": "string"}},
        ["path"],
    ),
    _tool(
        "local_status",
        "Report whether this machine is running the local stack: the tier "
        "gateway, the Anthropic bridge, and whether the ChatGPT and Claude "
        "desktop apps are pointed at the local path without a sign-in.",
        {},
    ),
    _tool(
        "ask",
        "Run a prompt through the local gateway. Set domain=legal for "
        "legal/compliance work, domain=forensics for digital forensics and incident "
        "response, or domain=security for app security: the domain loads its "
        "specialist system prompt and skill playbook and picks its own model. "
        "Without a domain, model=fast/deep/best answer general and code tasks.",
        {
            "prompt": {"type": "string"},
            "model": {"type": "string", "default": "best"},
            "domain": {"type": "string", "enum": sorted(DOMAINS)},
            "max_tokens": {"type": "integer", "default": 1024},
        },
        ["prompt"],
    ),
    _tool(
        "run_checks",
        "Detect and run a project's tests, returning the pass/fail log. The commands "
        "are always detected from the project; a client cannot choose what runs.",
        {"path": {"type": "string"}},
        ["path"],
    ),
    _tool(
        "delegate",
        "Run a local coding agent on a project. Read-only by default; set write=true "
        "to allow edits. The agent still asks before acting, and this tool can never "
        "disable its approval prompts. Returns the agent's output and success flag.",
        {
            "prompt": {"type": "string"},
            "path": {"type": "string"},
            "client": {
                "type": "string",
                "enum": ["codex", "claude"],
                "default": "codex",
            },
            "write": {
                "type": "boolean",
                "default": False,
                "description": "Allow file edits; false runs read-only/plan mode",
            },
            "timeout": {"type": "integer", "default": 240},
        },
        ["prompt", "path"],
    ),
    _tool(
        "browser_open",
        "Open a visible local Chromium session at a URL and return the page state. "
        "Pass allowed_domains to restrict navigation to a set of hosts.",
        {
            "url": {"type": "string"},
            "allow_local": {"type": "boolean", "default": False},
            "headless": {"type": "boolean", "default": False},
            "allowed_domains": {
                "type": "array",
                "items": {"type": "string"},
                "default": [],
            },
        },
        ["url"],
    ),
    _tool(
        "browser_observe",
        "Return the current browser URL, visible text, and numbered interactive elements.",
        {},
    ),
    _tool(
        "browser_act",
        "Perform one browser action: navigate, click, fill, select, press, scroll, "
        "extract, handoff, or done. Destructive actions require confirm=true.",
        {
            "action": {
                "type": "string",
                "enum": [
                    "navigate",
                    "click",
                    "hover",
                    "fill",
                    "select",
                    "press",
                    "scroll",
                    "extract",
                    "wait",
                    "handoff",
                    "done",
                ],
            },
            "url": {"type": "string"},
            "id": {"type": "integer"},
            "text": {"type": "string"},
            "key": {"type": "string"},
            "value": {"type": "string"},
            "direction": {"type": "string", "enum": ["up", "down", "top", "bottom"]},
            "amount": {"type": "integer"},
            "seconds": {"type": "number", "default": 1},
            "confirm": {"type": "boolean", "default": False},
        },
        ["action"],
    ),
    _tool(
        "browser_screenshot",
        "Save a screenshot of the visible browser page; returns its path and PNG image content.",
        {},
    ),
    _tool("browser_close", "Close the local browser session.", {}),
    _tool(
        "browser_task",
        "Run an autonomous browser task with the local model: opens the URL (if not "
        "already open), plans and performs actions until done or blocked, and "
        "returns a summary plus any extracted text. Destructive actions are "
        "cancelled unless confirm_destructive is true.",
        {
            "url": {"type": "string"},
            "task": {"type": "string"},
            "allow_local": {"type": "boolean", "default": False},
            "headless": {"type": "boolean", "default": False},
            "allowed_domains": {
                "type": "array",
                "items": {"type": "string"},
                "default": [],
            },
            "max_steps": {"type": "integer", "default": 50},
            "confirm_destructive": {"type": "boolean", "default": False},
            "model": {"type": "string", "default": "local-agent"},
        },
        ["url", "task"],
    ),
    _tool(
        "browser_back",
        "Navigate back in the browser history and return the page state.",
        {},
    ),
    _tool(
        "browser_forward",
        "Navigate forward in the browser history and return the page state.",
        {},
    ),
    _tool(
        "browser_reload",
        "Reload the current page and return the page state.",
        {},
    ),
    _tool(
        "browser_wait",
        "Wait for a number of seconds for the page to settle, then return state.",
        {"seconds": {"type": "number", "default": 2}},
    ),
    _tool(
        "browser_search",
        "Open a search engine results page for a query and return the page state.",
        {
            "query": {"type": "string"},
            "engine": {
                "type": "string",
                "enum": ["duckduckgo", "google", "bing"],
                "default": "duckduckgo",
            },
        },
        ["query"],
    ),
    _tool(
        "run_command",
        "Run a shell command on this Mac and return its output. This is full local "
        "computer control: use it for builds, tests, git, package managers, ssh, "
        "adb and any CLI. A leading sudo uses the macOS authorization dialog. "
        "Destructive commands are refused unless SOVEREIGN_MCP_UNRESTRICTED=1. "
        "Output is truncated.",
        {
            "command": {"type": "string"},
            "cwd": {"type": "string", "description": "Working directory; defaults to $HOME"},
            "timeout": {"type": "integer", "default": 300},
        },
        ["command"],
    ),
]


def list_skills_payload(query: str = "") -> list[dict[str, str]]:
    from .skills import search_skills
    from .skills_install import load_curated

    needle = query.strip()
    if needle:
        return [
            {"name": name, "description": description}
            for name, description in search_skills(needle, limit=80)
        ]
    rows = []
    for skill in load_curated():
        rows.append({"name": skill.name, "description": skill.description})
    return rows


def load_skills_payload(
    names: list[str] | None = None,
    query: str = "",
    limit: int = 10,
    max_tokens: int = 6000,
) -> dict[str, Any]:
    from .skills import search_skills
    from .skills_install import get_skill, load_curated
    from .skills_safety import scan

    wanted = [str(name).strip() for name in (names or []) if str(name).strip()]
    wanted = list(dict.fromkeys(wanted))
    cap = max(1, min(int(limit or 10), MAX_BULK_SKILLS))
    selected: dict[str, Any] = {}
    missing: list[str] = []

    for name in wanted:
        skill = get_skill(name)
        if skill is None:
            missing.append(name)
        elif skill.name not in selected:
            selected[skill.name] = skill

    needle = query.strip()
    if needle:
        for name, _description in search_skills(needle, limit=cap):
            if len(selected) >= cap:
                break
            if name in selected:
                continue
            skill = get_skill(name)
            if skill is not None:
                selected[skill.name] = skill

    if not wanted and not needle:
        for skill in load_curated()[:cap]:
            selected[skill.name] = skill

    budget = max(200, min(100_000, max_tokens)) * 4
    used = 0
    rows: list[dict[str, Any]] = []
    omitted: list[str] = []
    for skill in list(selected.values())[:cap]:
        body = skill.body
        room = budget - used
        if room < 400:
            omitted.append(skill.name)
            continue
        text = body[: min(len(body), MAX_SKILL_BODY_CHARS, room)]
        truncated = len(text) < len(body)
        used += len(text)
        found = scan(body)
        rows.append(
            {
                "name": skill.name,
                "description": skill.description,
                "body": text,
                "truncated": truncated,
                "tokens": max(1, len(text) // 4),
                "risk": found.risk,
                "warnings": [found.warning()] if found.warning() else [],
            }
        )
    return {
        "skills": rows,
        "missing": missing,
        "omitted": omitted,
        "tokens_used": used // 4,
        "budget_tokens": budget // 4,
    }


def _list_packs_payload() -> list[dict[str, str]]:
    from . import packs

    return [
        {
            "key": key,
            "label": pack.label,
            "domain": pack.domain,
            "task": str(pack.task),
            "summary": pack.summary,
        }
        for key, pack in sorted(packs.PACKS.items())
    ]


def _pack_profile_payload(key: str) -> dict[str, Any]:
    from . import packs

    pack = packs.get_pack(key)
    if pack is None:
        raise ValueError(f"unknown pack: {key}")
    skills = packs.pack_skills(pack, limit=6)
    return {
        "key": pack.key,
        "label": pack.label,
        "domain": pack.domain,
        "task": str(pack.task),
        "summary": pack.summary,
        "guardrails": list(pack.guardrails),
        "steps": list(pack.steps),
        "deliverables": list(pack.deliverables),
        "model_queries": list(pack.model_queries),
        "suggested_skills": [
            {"name": name, "description": packs._first(desc)} for name, desc in skills
        ],
    }


def _run_pack(key: str, prompt: str, model: str, max_tokens: int) -> str:
    from .config import Settings
    from .packs import brief_block, get_pack, pack_skills
    from .skills import read_skill
    from .summarize import complete

    pack = get_pack(key)
    if pack is None:
        raise ValueError(f"unknown pack: {key}")
    if not prompt.strip():
        raise ValueError("prompt is empty")
    domain = DOMAINS[pack.domain]
    skills = pack_skills(pack, limit=8)
    # A pack produces a work product, so it gets the domain's specialist prompt
    # but not the short VERDICT protocol.
    parts = [domain.system, brief_block(pack, skills)]
    # The model cannot call tools inside one completion, so the matching skill
    # bodies have to travel with the prompt. Cap the total so the pack cannot
    # swallow the context window.
    budget = 12_000
    for name, _description in skills[:4]:
        body = read_skill(name)
        if not body:
            continue
        chunk = body.replace("{{prompt}}", prompt)[: min(4_000, budget)]
        if not chunk.strip():
            continue
        parts.append(f"### Skill: {name}\n{chunk}")
        budget -= len(chunk)
        if budget <= 0:
            break
    messages = [
        {"role": "system", "content": "\n\n".join(parts)},
        {"role": "user", "content": prompt},
    ]
    settings = Settings.load()
    return complete(settings.router_url, model or domain.alias, messages, max_tokens=max_tokens)


def _repo_map(path: str, max_files: int, max_tokens: int) -> str:
    from .repomap import repo_map

    root = _workspace_path(path)
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    limited_files = max(1, min(5_000, max_files))
    limited_tokens = max(200, min(20_000, max_tokens))
    return repo_map(root, max_files=limited_files, max_tokens=limited_tokens)


def _repo_search(
    path: str,
    query: str,
    regex: bool,
    glob: str | None,
    limit: int,
    code_only: bool = True,
) -> list[str]:
    from .repomap import search_repo

    root = _workspace_path(path)
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    hits = search_repo(
        root,
        query,
        regex=regex,
        glob=glob,
        limit=max(1, min(300, limit)),
        code_only=code_only,
    )
    return [hit.as_line() for hit in hits] or ["no matches"]


def _repo_write(
    path: str,
    content: str,
    overwrite: bool,
    expected_sha256: str | None,
) -> dict[str, Any]:
    from .repoedit import write_text

    target = _workspace_path(path)
    if target.exists() and not overwrite and not expected_sha256:
        raise ValueError(f"{target} exists; pass overwrite=true or expected_sha256 to replace it")
    result = write_text(target, content, expected_sha256=expected_sha256)
    _audit("repo_write", path=str(target), bytes=result.bytes, created=result.created)
    return {
        "path": result.path,
        "bytes": result.bytes,
        "created": result.created,
        "sha256": result.sha256,
    }


def _repo_edit(
    path: str,
    old: str,
    new: str,
    replace_all: bool,
    dry_run: bool,
) -> dict[str, Any]:
    from .repoedit import edit_text, preview

    target = _workspace_path(path)
    if dry_run:
        return {"path": str(target), "diff": preview(target, old, new), "dry_run": True}
    result = edit_text(target, old, new, replace_all=replace_all)
    _audit("repo_edit", path=str(target), replacements=result.replacements)
    return {
        "path": result.path,
        "replacements": result.replacements,
        "first_line": result.first_line,
        "sha256": result.sha256,
    }


def _repo_patch(root: str, patch: str) -> dict[str, Any]:
    from .repoedit import apply_patch

    base = _workspace_path(root)
    result = apply_patch(base, patch)
    _audit("repo_patch", path=result.path, changed=result.replacements)
    return {"path": result.path, "changed": result.replacements, "sha256": result.sha256}


def _repo_read(path: str, start: int, end: int) -> dict[str, Any]:
    from .repomap import read_slice

    target = _workspace_path(path)
    return read_slice(target, start=start, end=end, max_chars=64000)


def _run_command(command: str, cwd: str = "", timeout: int = 120) -> dict[str, Any]:
    _ensure_computer()
    text = command.strip()
    if not text:
        raise ValueError("command is empty")
    if _denied_command(text):
        raise ValueError("refused: this command could destroy the machine or its data")
    workdir = Path(cwd).expanduser() if cwd else Path.home()
    if not workdir.is_dir():
        raise ValueError(f"not a directory: {workdir}")
    budget = max(1, min(7200, int(timeout or 120)))
    _audit("run_command", command=text, cwd=str(workdir), timeout=budget)
    from .terminal import run_shell

    result = run_shell(text, cwd=workdir, timeout=budget)
    return {
        "ok": result["ok"],
        "returncode": result["returncode"],
        "stdout": _truncate(result["stdout"]),
        "stderr": _truncate(result["stderr"]),
        "cwd": result["cwd"],
        "privileged": result.get("privileged", False),
    }


def _hf_status_payload() -> dict[str, Any]:
    from . import hf

    status = hf.token_status(verify=False)
    token_mode = ""
    if status.present:
        try:
            token_mode = oct(status.path.stat().st_mode & 0o777)
        except OSError:
            token_mode = ""
    return {
        "token": status.to_dict(),
        "token_mode": token_mode,
        "cli": {"path": hf.hf_cli_path() or "", "version": hf.hf_cli_version()},
        "cache_dir": str(hf.hub_cache_dir()),
        "download_dir": str(hf.DOWNLOAD_ROOT),
        "dataset_dir": str(hf.DATASET_DOWNLOAD_ROOT),
    }


def _hf_search_payload(
    query: str,
    limit: int,
    gguf_only: bool,
    author: str | None,
    sort: str,
    repo_type: str = "model",
) -> list[dict[str, Any]]:
    from . import hf

    rows = hf.search_models(
        query,
        limit=limit,
        gguf_only=gguf_only,
        author=author,
        sort=sort,
        token=hf.resolve_token()[0] or None,
        repo_type=repo_type,
    )
    return [row.to_dict() for row in rows]


def _hf_info_payload(
    repo_id: str,
    include_files: bool,
    repo_type: str = "model",
) -> dict[str, Any]:
    from . import hf

    info = hf.info_model(
        repo_id,
        token=hf.resolve_token()[0] or None,
        repo_type=repo_type,
    )
    return info.to_dict(include_files=include_files)


def _hf_local_payload(repo_type: str = "all") -> list[dict[str, Any]]:
    from . import hf

    kind = None if repo_type in {"", "all"} else repo_type
    return [row.to_dict() for row in hf.local_repos(kind)]


def _models_payload() -> dict[str, Any]:
    import asyncio

    from .config import Settings
    from .status import collect

    settings = Settings.load()
    snap = asyncio.run(collect(settings))
    local = [
        {"tag": view.tag, "role": view.spec.role, "context": view.spec.max_context}
        for view in snap.installed
    ]
    from .tier_gateway import catalog_models, installed_models

    # The names a client may ask for: the tiers, the quality routes, the local
    # aliases and the installed models, with the model behind each one.
    routes = [
        {
            "id": entry["id"],
            "tier": entry["tier"],
            "model": entry["model"],
            "context": entry["context"],
        }
        for entry in catalog_models(installed_models())
    ]
    return {
        "local": local,
        "routes": routes,
        "gateway": snap.settings.gateway_url,
        "router": snap.settings.router_url,
    }


def _best_model(task: str) -> dict[str, Any]:
    import asyncio

    from .config import Settings
    from .router import choose, task_from_name
    from .status import collect

    settings = Settings.load()
    snap = asyncio.run(collect(settings))
    selection = choose(
        task_from_name(task),
        snap.views,
        snap.potential_free_gb,
        max_context=settings.max_context,
    )
    return {
        "task": task,
        "model": selection.tag,
        "context": selection.context,
        "reason": selection.reason,
    }


def _project_context(path: str) -> str:
    from .memory import project_context

    target = Path(path).expanduser().resolve()
    _refuse_sensitive(target)
    memory = project_context(target)
    files: list[str] = []
    try:
        for entry in sorted(target.iterdir()):
            if entry.name.startswith("."):
                continue
            files.append(entry.name + ("/" if entry.is_dir() else ""))
            if len(files) >= 60:
                break
    except OSError:
        pass
    parts = [f"# Project {target}", "Files: " + ", ".join(files)]
    if memory:
        parts += ["", memory]
    return "\n".join(parts)


def _ask(prompt: str, model: str, max_tokens: int, domain_key: str = "") -> str:
    from .config import Settings
    from .domains import FORCE_VERDICT, system_prompt, verdict
    from .skills import read_skill, render_skill
    from .summarize import complete

    settings = Settings.load()
    messages = [{"role": "user", "content": prompt}]
    domain = None
    if domain_key:
        domain = DOMAINS.get(domain_key)
        if domain is None:
            raise ValueError(f"unknown domain: {domain_key}")
        # The domain owns the model choice unless the caller names one.
        if model in {"", "auto", "best"}:
            model = domain.alias
        system = system_prompt(domain)
        if domain.skill and read_skill(domain.skill) is not None:
            system += "\n\n" + render_skill(domain.skill, prompt)
        messages = [{"role": "system", "content": system}, *messages]
    answer = complete(settings.router_url, model, messages, max_tokens=max_tokens)
    if domain is not None and verdict(answer) is None:
        if len(answer) >= max_tokens * 3:
            # It almost certainly hit the output cap, not ignored the protocol:
            # retry with room to finish instead of discarding the analysis.
            answer = complete(
                settings.router_url,
                model,
                messages,
                max_tokens=max(max_tokens * 2, 800),
            )
        else:
            answer = complete(
                settings.router_url,
                model,
                [
                    *messages,
                    {"role": "assistant", "content": answer},
                    {"role": "user", "content": FORCE_VERDICT},
                ],
                max_tokens=max(max_tokens, 200),
            )
    return answer


_BROWSER_LOCK = threading.Lock()
_BROWSER: Any = None
_BROWSER_MODE: Any = None


def _browser_policy(allow_local: bool, allowed_domains: list[str] | None = None) -> Any:
    from .browser.actions import BrowserPolicy

    return BrowserPolicy(allow_local=allow_local, allowed_domains=tuple(allowed_domains or ()))


def _start_browser(policy: Any, headless: bool, target: str, mode: Any) -> None:
    """Start a browser session and cache it only once it is usable."""
    global _BROWSER, _BROWSER_MODE
    from .browser.executor import BrowserSession
    from .config import LOCAL_AI_ROOT

    session = BrowserSession(
        profile_dir=LOCAL_AI_ROOT / "data" / "browser" / "profile",
        policy=policy,
        headless=headless,
        timeout_ms=120000,
    )
    try:
        session.start(target)
    except Exception:
        session.close()
        raise
    _BROWSER = session
    _BROWSER_MODE = mode


def _browser_open(
    url: str,
    allow_local: bool = False,
    headless: bool = False,
    allowed_domains: list[str] | None = None,
) -> dict[str, Any]:
    global _BROWSER, _BROWSER_MODE
    from .browser.actions import check_url

    with _BROWSER_LOCK:
        mode = (allow_local, headless, tuple(allowed_domains or ()))
        if _BROWSER is not None and mode != _BROWSER_MODE:
            _BROWSER.close()
            _BROWSER = None
            _BROWSER_MODE = None
        policy = _browser_policy(allow_local, allowed_domains)
        target = check_url(url, policy)
        if _BROWSER is None or getattr(_BROWSER, "page", None) is None:
            if _BROWSER is not None:
                _BROWSER.close()
                _BROWSER = None
            _start_browser(policy, headless, target, mode)
        else:
            try:
                _BROWSER.goto(target)
            except Exception:
                # The user closed the window (or Chromium crashed) while the
                # session was cached. Rebuild once instead of failing every
                # later call until the MCP process restarts.
                _BROWSER.close()
                _BROWSER = None
                _start_browser(policy, headless, target, mode)
        return _browser_observation(_BROWSER.observe())


def _browser_observation(observation: dict[str, Any]) -> dict[str, Any]:
    return {
        "url": observation.get("url"),
        "title": observation.get("title"),
        "captcha": observation.get("captcha"),
        "auth_required": observation.get("auth_required", observation.get("captcha")),
        "text": str(observation.get("text") or "")[:12000],
        "elements": observation.get("elements") or [],
    }


def _browser_observe() -> dict[str, Any]:
    global _BROWSER
    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        return _browser_observation(_BROWSER.observe())


def _browser_act(arguments: dict[str, Any]) -> dict[str, Any]:
    global _BROWSER
    from .browser.actions import parse_action

    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        payload = {
            key: value
            for key, value in arguments.items()
            if key
            in {
                "action",
                "url",
                "id",
                "text",
                "key",
                "value",
                "direction",
                "amount",
                "seconds",
                "summary",
                "reason",
            }
        }
        action = parse_action(payload)
        confirm = bool(arguments.get("confirm", False))
        result = _BROWSER.perform(action, confirm=lambda _message: confirm)
        return {
            "result": result,
            "page": _browser_observation(_BROWSER.observe())
            if action.kind not in {"done", "handoff"}
            else None,
        }


def _browser_screenshot() -> list[dict[str, Any]]:
    global _BROWSER
    from .config import LOCAL_AI_ROOT

    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        folder = LOCAL_AI_ROOT / "data" / "browser" / "screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"mcp-{int(__import__('time').time())}.png"
        shot = _BROWSER.screenshot(path)
        if shot is None:
            raise ValueError("screenshot failed")
        content: list[dict[str, Any]] = [{"type": "text", "text": str(shot)}]
        try:
            data = shot.read_bytes()
            if len(data) <= 5_000_000:
                content.append(
                    {
                        "type": "image",
                        "data": base64.b64encode(data).decode(),
                        "mimeType": "image/png",
                    }
                )
        except OSError:
            pass
        return content


def _browser_task(
    url: str,
    task: str,
    allow_local: bool = False,
    headless: bool = False,
    allowed_domains: list[str] | None = None,
    max_steps: int = 50,
    confirm_destructive: bool = False,
    model: str = "local-agent",
) -> dict[str, Any]:
    global _BROWSER, _BROWSER_MODE
    from .browser.actions import BrowserPolicy, PolicyError, check_url
    from .browser.agent import BrowserAgent, ModelPlanner
    from .browser.executor import BrowserSession
    from .config import LOCAL_AI_ROOT, Settings

    settings = Settings.load()
    with _BROWSER_LOCK:
        mode = (allow_local, headless, tuple(allowed_domains or ()))
        if _BROWSER is not None and (
            mode != _BROWSER_MODE or getattr(_BROWSER, "page", None) is None
        ):
            _BROWSER.close()
            _BROWSER = None
            _BROWSER_MODE = None
        policy = BrowserPolicy(
            allow_local=allow_local,
            allowed_domains=tuple(allowed_domains or ()),
        )
        try:
            target = check_url(url, policy)
        except PolicyError as exc:
            return {"error": str(exc)}
        if _BROWSER is None:
            _BROWSER = BrowserSession(
                profile_dir=LOCAL_AI_ROOT / "data" / "browser" / "profile",
                policy=policy,
                headless=headless,
                timeout_ms=120000,
            )
            try:
                _BROWSER.start(target)
            except Exception as exc:
                _BROWSER.close()
                _BROWSER = None
                _BROWSER_MODE = None
                return {"error": f"could not start browser: {exc}"}
            _BROWSER_MODE = mode
        else:
            try:
                _BROWSER.goto(target)
            except Exception as exc:
                return {"error": f"navigation failed: {exc}"}

        session = _BROWSER
        planner = ModelPlanner(settings.gateway_url, model=model)

        def confirm(_message: str) -> bool:
            return bool(confirm_destructive)

        agent = BrowserAgent(
            session=session,
            planner=planner,
            policy=policy,
            max_steps=max(1, min(100, int(max_steps))),
            headless=headless,
            confirm=confirm if confirm_destructive else None,
            pause=None,
            screenshots_dir=LOCAL_AI_ROOT / "data" / "browser" / "screenshots",
        )
        try:
            result = agent.run(task)
        except Exception as exc:
            return {"error": str(exc), "page": _browser_observation(session.observe())}
        return {
            "summary": result.summary,
            "stopped": result.stopped,
            "steps": result.steps,
            "extracts": result.extracts,
            "screenshots": agent.screenshots,
            "page": (
                _browser_observation(session.observe())
                if result.stopped not in {"done", "handoff"}
                else None
            ),
        }


def _browser_close() -> dict[str, Any]:
    global _BROWSER, _BROWSER_MODE
    with _BROWSER_LOCK:
        if _BROWSER is not None:
            _BROWSER.close()
        _BROWSER = None
        _BROWSER_MODE = None
        return {"ok": True}


def _browser_back() -> dict[str, Any]:
    global _BROWSER
    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        url = _BROWSER.back()
        return {
            "result": {"ok": True, "detail": f"navigated back to {url}"},
            "page": _browser_observation(_BROWSER.observe()),
        }


def _browser_forward() -> dict[str, Any]:
    global _BROWSER
    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        url = _BROWSER.forward()
        return {
            "result": {"ok": True, "detail": f"navigated forward to {url}"},
            "page": _browser_observation(_BROWSER.observe()),
        }


def _browser_reload() -> dict[str, Any]:
    global _BROWSER
    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        url = _BROWSER.reload()
        return {
            "result": {"ok": True, "detail": f"reloaded {url}"},
            "page": _browser_observation(_BROWSER.observe()),
        }


def _browser_wait(seconds: float = 2) -> dict[str, Any]:
    global _BROWSER
    import time as _time

    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        _time.sleep(max(0.0, min(10.0, float(seconds))))
        return {
            "result": {"ok": True, "detail": f"waited {seconds:g}s"},
            "page": _browser_observation(_BROWSER.observe()),
        }


def _browser_search(query: str, engine: str = "duckduckgo") -> dict[str, Any]:
    global _BROWSER
    from urllib.parse import quote_plus

    urls = {
        "duckduckgo": "https://duckduckgo.com/?q=",
        "google": "https://www.google.com/search?q=",
        "bing": "https://www.bing.com/search?q=",
    }
    base = urls.get(engine, urls["duckduckgo"])
    target = base + quote_plus(query)
    with _BROWSER_LOCK:
        if _BROWSER is None:
            raise ValueError("browser is not open; call browser_open first")
        _BROWSER.goto(target)
        return {
            "result": {"ok": True, "detail": f"searched {engine} for {query}"},
            "page": _browser_observation(_BROWSER.observe()),
        }


def _delegate(
    prompt: str,
    path: str,
    client: str = "codex",
    write: bool = False,
    timeout: int = 240,
) -> dict[str, Any]:
    from .agents import build_headless, run_headless
    from .config import Settings

    target = Path(path).expanduser().resolve()
    if not target.is_dir():
        raise ValueError(f"not a directory: {target}")
    _refuse_sensitive(target)
    if client not in {"codex", "claude"}:
        raise ValueError("delegate supports codex or claude")
    seconds = max(30, min(int(timeout or 240), 7200))
    plan = build_headless(
        client,
        "local",
        target,
        prompt,
        Settings.load(),
        "auto",
        # The MCP path never turns the agent's approval prompts off: a
        # connected client must not be able to run an agent unattended.
        # `write` still allows edits, but the agent keeps asking the human.
        unattended=False,
        write=write,
        wall_time=seconds,
    )
    ok, output = run_headless(plan, timeout=float(seconds))
    return {
        "ok": ok,
        "client": client,
        "write": write,
        "seconds": seconds,
        "output": output,
    }


def _checks(path: str, commands: list[str] | None = None) -> dict[str, Any]:
    """Run the project's own checks.

    `commands` is for internal callers only: the MCP tool schema does not
    offer it, and an explicit command still has to be an allow-listed test
    or lint runner.
    """
    from .checks import allowed_commands, detect_checks, run_allowed_checks, run_checks

    target = Path(path).expanduser().resolve()
    _refuse_sensitive(target)
    if commands:
        chosen = allowed_commands(commands)
        result = run_allowed_checks(target, chosen, timeout=3600.0)
    else:
        chosen = detect_checks(target)
        result = run_checks(target, chosen, timeout=3600.0)
    return {"ok": result.ok, "commands": chosen, "log": result.log[-6000:]}


def _local_status() -> dict[str, Any]:
    """Whether this machine is running the local stack only.

    The desktop apps can answer this over their own MCP connection, which is
    the one place a "no sign-in" claim can be checked from inside the app.
    """
    from . import bridge as bridge_mod
    from .client_setup import claude_forced_local, codex_forced_local, codex_needs_openai_signin
    from .config import Settings

    settings = Settings.load()
    gateway: dict[str, Any] = {"up": False, "local_only": False, "tiers": {}}
    try:
        from .http import shared_client

        url = f"{settings.router_url.rstrip('/')}/health"
        health = shared_client(timeout=3.0, connect=3.0).get(url).json()
        gateway = {
            "up": True,
            "local_only": bool(health.get("local_only")),
            "tiers": health.get("tiers") or {},
        }
    except Exception:
        pass
    return {
        "local_only": bool(gateway["up"] and gateway["local_only"]),
        "gateway": gateway,
        "bridge_up": bridge_mod.port_open(port=4001),
        "apps": {
            "chatgpt": {
                "local": codex_forced_local(),
                "signin_required": codex_needs_openai_signin(),
            },
            "claude": {"local": claude_forced_local()},
        },
    }


def _pdf_figures_payload(
    figures: list[Any],
    max_pages: int = 8,
    budget: int = 1_500_000,
    total_pages: int | None = None,
) -> dict[str, Any]:
    """A bounded ``pdf_figures`` result.

    A 20-page render at 200 DPI is tens of megabytes of base64, which no MCP
    client can usefully load. Return the first pages, drop base64 once the
    payload budget is spent, and say so explicitly so a caller can render the
    rest in smaller batches.
    """
    limit = max(1, min(int(max_pages or 8), 50))
    selected = figures[:limit]
    payload: list[dict[str, Any]] = []
    used = 0
    for figure in selected:
        encoded = str(getattr(figure, "image_base64", "") or "")
        if used + len(encoded) > budget:
            encoded = ""
        used += len(encoded)
        payload.append(
            {
                "page": getattr(figure, "page", 0),
                "path": getattr(figure, "path", ""),
                "image_base64": encoded,
            }
        )
    return {
        "figures": payload,
        "total_pages": total_pages if total_pages is not None else len(figures),
        "returned_pages": len(payload),
        "truncated": (total_pages if total_pages is not None else len(figures)) > len(payload),
    }


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> str | list[dict[str, Any]]:
    args = arguments or {}
    if name == "list_models":
        return _text(_models_payload())
    if name == "best_model":
        return _text(_best_model(str(args.get("task") or "code")))
    if name == "list_skills":
        return _text(list_skills_payload(str(args.get("query") or "")))
    if name == "skills_for_task":
        from .skillrouter import playbook, route

        cards, note = route(
            str(args.get("task") or ""),
            limit=max(1, min(20, int(args.get("limit") or 8))),
            max_tokens=max(200, min(8000, int(args.get("max_tokens") or 3000))),
        )
        return _text(
            {
                "skills": [card.as_dict() for card in cards],
                "playbook": playbook(str(args.get("task") or "")),
                "note": note,
            }
        )
    if name == "get_skill":
        from .skills_install import get_skill

        wanted = str(args.get("name") or "")
        skill = get_skill(wanted)
        if skill is None:
            raise ValueError(f"unknown skill: {wanted}")
        return skill.body
    if name == "load_skills":
        names = args.get("names")
        if isinstance(names, str):
            names = [names]
        return _text(
            load_skills_payload(
                names=names,
                query=str(args.get("query") or ""),
                limit=int(args.get("limit") or 10),
                max_tokens=int(args.get("max_tokens") or 8000),
            )
        )
    if name == "list_packs":
        return _text(_list_packs_payload())
    if name == "pack_profile":
        return _text(_pack_profile_payload(str(args.get("key") or "")))
    if name == "run_pack":
        return _text(
            _run_pack(
                str(args.get("key") or ""),
                str(args.get("prompt") or ""),
                str(args.get("model") or ""),
                int(args.get("max_tokens") or 1500),
            )
        )
    if name == "repo_map":
        return _text(
            _repo_map(
                str(args.get("path") or "."),
                int(args.get("max_files") or 600),
                int(args.get("max_tokens") or 4000),
            )
        )
    if name == "repo_search":
        return _text(
            _repo_search(
                str(args.get("path") or "."),
                str(args.get("query") or ""),
                bool(args.get("regex", False)),
                str(args.get("glob") or "") or None,
                int(args.get("limit") or 100),
                bool(args.get("code_only", True)),
            )
        )
    if name == "repo_read":
        return _text(
            _repo_read(
                str(args.get("path") or ""),
                int(args.get("start") or 1),
                int(args.get("end") or 300),
            )
        )
    if name == "pdf_read":
        from .pdf import read_pdf

        doc = read_pdf(
            str(args.get("path") or ""),
            ocr=str(args.get("ocr") or "auto"),
            dpi=int(args.get("dpi") or 200),
            render_images=bool(args.get("render_images", False)),
        )
        return _text(doc.to_dict())
    if name == "pdf_ocr":
        from pathlib import Path

        from .pdf import ocr_image, ocr_pdf

        pdf_target = Path(str(args.get("path") or "")).expanduser()
        if pdf_target.suffix.lower() == ".pdf":
            return _text(
                ocr_pdf(
                    pdf_target,
                    dpi=int(args.get("dpi") or 200),
                    lang=str(args.get("lang") or "eng"),
                )
            )
        return _text(ocr_image(pdf_target, lang=str(args.get("lang") or "eng")))
    if name == "pdf_auto":
        from .pdf import auto_read

        auto_doc: Any = auto_read(
            str(args.get("source") or ""),
            dpi=int(args.get("dpi") or 200),
            lang=str(args.get("lang") or "eng"),
        )
        return _text(auto_doc.to_dict() if hasattr(auto_doc, "to_dict") else str(auto_doc))
    if name == "pdf_tables":
        from .pdf import extract_tables

        tables = extract_tables(str(args.get("path") or ""))
        return _text([t.__dict__ if hasattr(t, "__dict__") else str(t) for t in tables])
    if name == "pdf_figures":
        from .pdf import extract_figures, page_count

        source = str(args.get("path") or "")
        limit = max(1, min(int(args.get("max_pages") or 8), 50))
        figures = extract_figures(source, dpi=int(args.get("dpi") or 200), last=limit)
        try:
            total = page_count(source)
        except Exception:
            total = len(figures)
        return _text(_pdf_figures_payload(figures, max_pages=limit, total_pages=total))
    if name == "repo_write":
        return _text(
            _repo_write(
                str(args.get("path") or ""),
                str(args.get("content") or ""),
                bool(args.get("overwrite", False)),
                str(args.get("expected_sha256") or "") or None,
            )
        )
    if name == "repo_edit":
        return _text(
            _repo_edit(
                str(args.get("path") or ""),
                str(args.get("old") or ""),
                str(args.get("new") or ""),
                bool(args.get("replace_all", False)),
                bool(args.get("dry_run", False)),
            )
        )
    if name == "repo_patch":
        return _text(
            _repo_patch(
                str(args.get("path") or "."),
                str(args.get("patch") or ""),
            )
        )
    if name == "run_command":
        return _text(
            _run_command(
                str(args.get("command") or ""),
                str(args.get("cwd") or ""),
                int(args.get("timeout") or 300),
            )
        )
    if name == "hf_status":
        return _text(_hf_status_payload())
    if name == "search_hf_models":
        return _text(
            _hf_search_payload(
                str(args.get("query") or ""),
                int(args.get("limit") or 30),
                bool(args.get("gguf_only", False)),
                str(args.get("author") or "") or None,
                str(args.get("sort") or "downloads"),
            )
        )
    if name == "hf_model_info":
        return _text(
            _hf_info_payload(
                str(args.get("repo_id") or ""),
                bool(args.get("files", False)),
            )
        )
    if name == "search_hf_datasets":
        return _text(
            _hf_search_payload(
                str(args.get("query") or ""),
                int(args.get("limit") or 30),
                False,
                str(args.get("author") or "") or None,
                str(args.get("sort") or "downloads"),
                "dataset",
            )
        )
    if name == "hf_dataset_info":
        return _text(
            _hf_info_payload(
                str(args.get("repo_id") or ""),
                bool(args.get("files", False)),
                "dataset",
            )
        )
    if name == "list_hf_local":
        return _text(_hf_local_payload(str(args.get("repo_type") or "all")))
    if name == "project_context":
        return _project_context(str(args.get("path") or "."))
    if name == "local_status":
        return _text(_local_status())
    if name == "ask":
        return _ask(
            str(args.get("prompt") or ""),
            str(args.get("model") or "best"),
            int(args.get("max_tokens") or 1024),
            str(args.get("domain") or ""),
        )
    if name == "run_checks":
        # The tool schema has no "commands" parameter: the client never picks
        # what runs on this Mac, only where the project is.
        target = str(args.get("path") or ".")
        return _text(_checks(target))
    if name == "browser_open":
        return _text(
            _browser_open(
                str(args.get("url") or ""),
                bool(args.get("allow_local", False)),
                bool(args.get("headless", False)),
                list(args.get("allowed_domains") or []),
            )
        )
    if name == "browser_observe":
        return _text(_browser_observe())
    if name == "browser_act":
        return _text(_browser_act(args))
    if name == "browser_screenshot":
        return _browser_screenshot()
    if name == "browser_back":
        return _text(_browser_back())
    if name == "browser_forward":
        return _text(_browser_forward())
    if name == "browser_reload":
        return _text(_browser_reload())
    if name == "browser_wait":
        return _text(_browser_wait(float(args.get("seconds") or 2)))
    if name == "browser_search":
        return _text(
            _browser_search(str(args.get("query") or ""), str(args.get("engine") or "duckduckgo"))
        )
    if name == "browser_task":
        return _text(
            _browser_task(
                str(args.get("url") or ""),
                str(args.get("task") or ""),
                bool(args.get("allow_local", False)),
                bool(args.get("headless", False)),
                list(args.get("allowed_domains") or []),
                int(args.get("max_steps") or 50),
                bool(args.get("confirm_destructive", False)),
                str(args.get("model") or "local-agent"),
            )
        )
    if name == "browser_close":
        return _text(_browser_close())
    if name == "delegate":
        return _text(
            _delegate(
                str(args.get("prompt") or ""),
                str(args.get("path") or "."),
                str(args.get("client") or "codex"),
                bool(args.get("write", False)),
                int(args.get("timeout") or 240),
            )
        )
    raise ValueError(f"unknown tool: {name}")


def resources() -> list[dict[str, Any]]:
    from .skills_install import load_curated

    rows = [
        {
            "uri": f"sovereign://skills/{skill.name}",
            "name": skill.name,
            "description": skill.description,
            "mimeType": "text/markdown",
        }
        for skill in load_curated()
    ]
    rows.append(
        {
            "uri": "sovereign://models",
            "name": "models",
            "description": "Installed local models",
            "mimeType": "application/json",
        }
    )
    return rows


def read_resource(uri: str) -> str:
    if uri == "sovereign://models":
        return _text(_models_payload())
    if uri.startswith("sovereign://skills/"):
        from .skills_install import load_curated

        name = uri.rsplit("/", 1)[-1]
        for skill in load_curated():
            if skill.name == name:
                return skill.body
    raise ValueError(f"unknown resource: {uri}")


def prompts() -> list[dict[str, Any]]:
    from .skills_install import load_curated

    return [
        {
            "name": skill.name,
            "description": skill.description,
            "arguments": [
                {"name": "context", "description": "Code or task context", "required": False}
            ],
        }
        for skill in load_curated()
    ]


def get_prompt(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    from .skills_install import load_curated

    for skill in load_curated():
        if skill.name == name:
            context = str((arguments or {}).get("context") or "")
            text = skill.body
            if context:
                text += "\n\n## Context\n\n" + context
            return {
                "description": skill.description,
                "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
            }
    raise ValueError(f"unknown prompt: {name}")


def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = str(message.get("method") or "")
    request_id = message.get("id")
    params = message.get("params") or {}
    if method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            requested = str(params.get("protocolVersion") or "")
            # Echo a version we actually implement; otherwise advertise ours
            # and let the client decide whether it can continue.
            negotiated = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else PROTOCOL_VERSION
            result: Any = {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                "serverInfo": {"name": "sovereign-code", "version": __version__},
                "instructions": (
                    "Sovereign Code exposes this Mac's local models, skills, project "
                    "memory, and checks. Use list_models for availability, ask with "
                    "model=fast for quick work or model=deep for code/reasoning, "
                    "model=legal for legal/compliance work, model=forensics for "
                    "digital forensics and incident response, or set domain=legal / "
                    "domain=forensics on ask to load that specialist's playbook, "
                    "system prompt and model, "
                    "list_skills/get_skill/load_skills for workflows, run_checks to "
                    "verify, and delegate to run a real local Codex/Claude agent on "
                    "a project (read-only unless write=true; it never skips the "
                    "human's approvals). For legal, compliance, forensics, incident "
                    "response, pentest, red team, blue team, SOC, threat intelligence "
                    "or risk work, call run_pack with the matching key; it loads the "
                    "guardrails, steps, deliverables and skills before the model "
                    "answers. Navigate "
                    "code with repo_map/repo_search/repo_read and edit with "
                    "repo_write/repo_edit/repo_patch. "
                    "Task packs (pentest, redteam, blueteam, soc, threatintel, "
                    "vulnerability, risk, legal, compliance, forensics, ...) via "
                    "list_packs/pack_profile; run one with run_pack to load its "
                    "guardrails, steps, deliverables and skills before answering. "
                    "Browser control via browser_open/observe/act/"
                    "screenshot/back/forward/reload/wait/search/close. Hugging Face: "
                    "hf_status, search_hf_models/"
                    "hf_model_info, search_hf_datasets/hf_dataset_info, "
                    "list_hf_local. Downloads are an explicit CLI action "
                    "(`sovereign hf download`). Run shell commands via "
                    "run_command (requires SOVEREIGN_MCP_COMPUTER=1). "
                    "Do not claim a local model ran if ask fails."
                ),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = str(params.get("name") or "")
            try:
                output = call_tool(name, params.get("arguments") or {})
            except Exception as exc:
                # A tool that refuses or fails is a tool error, not a broken
                # server: report it in the result so clients can show it and
                # continue the turn.
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [{"type": "text", "text": str(exc)[:500]}],
                        "isError": True,
                    },
                }
            content = output if isinstance(output, list) else [{"type": "text", "text": output}]
            result = {"content": content, "isError": False}
        elif method == "resources/list":
            result = {"resources": resources()}
        elif method == "resources/read":
            result = {
                "contents": [
                    {
                        "uri": params.get("uri"),
                        "mimeType": "text/markdown",
                        "text": read_resource(str(params.get("uri") or "")),
                    }
                ]
            }
        elif method == "prompts/list":
            result = {"prompts": prompts()}
        elif method == "prompts/get":
            result = get_prompt(str(params.get("name") or ""), params.get("arguments"))
        else:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"method not found: {method}"},
            }
    except Exception as exc:  # MCP turns tool failures into error results
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32000, "message": str(exc)[:500]},
        }
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _warm_stack() -> None:
    """Best-effort start of the tier gateway before serving requests."""
    try:
        from .config import Settings
        from .tier_gateway import ensure_running as ensure_tier

        settings = Settings.load()
        ensure_tier(upstream=settings.gateway_url, ollama=settings.ollama_url)
    except Exception:
        pass


def _bearer_ok(header: str | None, token: str) -> bool:
    """Constant-time check of an ``Authorization: Bearer`` header."""
    if not token:
        return True
    return hmac.compare_digest((header or "").strip(), f"Bearer {token}")


def serve_http(host: str = "127.0.0.1", port: int = 8765, token: str | None = None) -> None:
    """Serve the same JSON-RPC handler over Streamable HTTP.

    The launchd service has always advertised this endpoint, but the CLI had
    no ``--http`` flag and no transport behind it, so the job exited with
    "unrecognized arguments" and launchd restarted it forever. POST accepts a
    single JSON-RPC message or a batch and answers with JSON; GET returns 405,
    which the Streamable HTTP spec permits for servers that do not offer a
    server-initiated SSE stream.

    A bearer token (``--token`` or ``SOVEREIGN_MCP_TOKEN``) is required to bind
    beyond loopback. With a token set, the loopback ``Host`` restriction is
    lifted and every request must carry ``Authorization: Bearer <token>``;
    without one the server stays loopback-only.
    """
    from .serverguard import BodyTooLarge, GuardedHandler, GuardedServer

    token = (token or os.environ.get("SOVEREIGN_MCP_TOKEN", "")).strip()
    if not token and host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("refusing to bind beyond loopback without --token or SOVEREIGN_MCP_TOKEN")

    allowed_origins = frozenset(
        {
            f"http://127.0.0.1:{int(port)}",
            f"http://localhost:{int(port)}",
            f"http://[::1]:{int(port)}",
        }
    )

    class Handler(GuardedHandler):
        protocol_version = "HTTP/1.1"
        server_version = "SovereignMCP/1.0"

        def log_message(self, *_args: object) -> None:
            return

        def parse_request(self) -> bool:
            if not token:
                return super().parse_request()
            # A token is the security boundary for remote use; Host is not.
            from http.server import BaseHTTPRequestHandler

            if not BaseHTTPRequestHandler.parse_request(self):
                return False
            if not _bearer_ok(self.headers.get("Authorization"), token):
                self.send_error(401, "missing or invalid bearer token")
                return False
            return True

        def _send_json(self, code: int, payload: Any) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _refuse_cross_origin(self) -> bool:
            """Reject browser requests from any other origin.

            ``Host`` already has to be loopback, but a web page can still POST
            to 127.0.0.1 with its own Origin. This endpoint can run shell
            commands, so a simple ``text/plain`` request must never reach it.
            Non-browser clients (curl, MCP connectors) send no Origin.
            """
            origin = (self.headers.get("Origin") or "").strip().lower().rstrip("/")
            if origin and origin not in allowed_origins:
                self.send_error(403, "cross-origin request refused")
                return True
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if content_type != "application/json":
                self.send_error(415, "Content-Type must be application/json")
                return True
            return False

        def do_POST(self) -> None:
            from .serverguard import content_length

            if self._refuse_cross_origin():
                return
            if not self.headers.get("Content-Length") and self.headers.get("Transfer-Encoding"):
                # Chunked bodies are not read by content_length(); answering
                # without consuming them would corrupt the next request on a
                # keep-alive connection.
                self.close_connection = True
                self.send_error(411, "Content-Length required")
                return
            try:
                length = content_length(self.headers.get("Content-Length"))
            except BodyTooLarge:
                self.send_error(413, "request body too large")
                return
            except ValueError:
                self.send_error(400, "invalid Content-Length")
                return
            raw = self.rfile.read(length)
            try:
                message = json.loads(raw)
            except ValueError:
                self._send_json(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "parse error"},
                    },
                )
                return
            if isinstance(message, list):
                responses: list[dict[str, Any]] = []
                for item in message:
                    if not isinstance(item, dict):
                        responses.append(
                            {
                                "jsonrpc": "2.0",
                                "id": None,
                                "error": {"code": -32600, "message": "invalid request"},
                            }
                        )
                        continue
                    response = handle(item)
                    if response is not None:
                        responses.append(response)
                if not responses:
                    # A batch made entirely of notifications has no reply;
                    # the Streamable HTTP spec asks for 202 with no body.
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_json(200, responses)
                return
            if not isinstance(message, dict):
                self._send_json(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32600, "message": "invalid request"},
                    },
                )
                return
            response = handle(message)
            if response is None:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send_json(200, response)

        def do_GET(self) -> None:
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()

    _warm_stack()
    server = GuardedServer((host, int(port)), Handler)
    print(f"sovereign MCP · http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def serve() -> None:
    """Read newline-delimited JSON-RPC from stdin, write to stdout."""
    _warm_stack()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict):
            continue
        response = handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    serve()
