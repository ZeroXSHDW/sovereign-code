"""Install the curated skill library into each client's native format.

The checkout carries a large flat library (``skills/*.md`` with YAML
frontmatter). Every client now understands the Agent Skills layout — a folder
per skill containing ``SKILL.md`` — except Continue, which uses prompt files.
This module turns one source of truth into each client's layout, plus a shared
index in the project's ``AGENTS.md`` / ``CLAUDE.md`` / ``QWEN.md``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import LOCAL_AI_ROOT, PROJECT_ROOT
from .skills import ensure_skills_dir, resolve_skill_path

SKILL_DIR = "skills"
INDEX_START = "<!-- sovereign-skills:start -->"
INDEX_END = "<!-- sovereign-skills:end -->"


def skill_roots() -> tuple[Path, ...]:
    """The directories a skill name may resolve into.

    A name is never allowed to reach outside them, whatever the caller
    passed in.
    """
    return (PROJECT_ROOT / SKILL_DIR, LOCAL_AI_ROOT / "config" / "skills")


# A deliberately small set: 22k skills would overwhelm every client's context.
CURATED_PATTERNS = (
    "addy--*.md",
    "sovereign--*.md",
    "accessibility-compliance--*.md",
    # Ponytail: the lazy-senior-dev ruleset and its review/audit/debt skills.
    "ponytail--*.md",
    # OpenCode plugin companions (installed on demand if present in the bank).
    "rtk--*.md",
    "graphify--*.md",
    "omniroute--*.md",
    "agent--architect.md",
    "agent--architect-review.md",
    "agent--code-reviewer.md",
    "agent--debugger.md",
    "agent--docs-architect.md",
    "agent--performance-engineer.md",
    "agent--security-auditor.md",
    "agent--test-automator.md",
)

QUALITY_PATTERNS = (
    "api-scaffolding--*.md",
    "backend-development--*.md",
    "cicd-automation--*.md",
    "cloud-infrastructure--*.md",
    "data-engineering--*.md",
    "database-design--*.md",
    "developer-essentials--*.md",
    "framework-migration--*.md",
    "frontend-mobile-development--*.md",
    "incident-response--*.md",
    "javascript-typescript--*.md",
    "kubernetes-operations--*.md",
    "llm-application-dev--*.md",
    "observability-monitoring--*.md",
    "python-development--*.md",
    "security-scanning--*.md",
    "shell-scripting--*.md",
    "skill-forge-essentials--*.md",
    "agent-teams--*.md",
    "llm-finetuning--*.md",
    "machine-learning-ops--*.md",
    "systems-programming--*.md",
)

TOP_AGENT_PATTERNS = (
    "agent--ai-engineer.md",
    "agent--backend-architect.md",
    "agent--database-architect.md",
    "agent--database-optimizer.md",
    "agent--deployment-engineer.md",
    "agent--devops-troubleshooter.md",
    "agent--error-detective.md",
    "agent--fastapi-pro.md",
    "agent--frontend-developer.md",
    "agent--incident-responder.md",
    "agent--legacy-modernizer.md",
    "agent--llm-finetuning-architect.md",
    "agent--llm-finetuning-eval-engineer.md",
    "agent--llm-finetuning-training-engineer.md",
    "agent--ml-engineer.md",
    "agent--mlops-engineer.md",
    "agent--observability-engineer.md",
    "agent--performance-engineer.md",
    "agent--prompt-engineer.md",
    "agent--python-pro.md",
    "agent--test-automator.md",
)

# Fastest / highest-leverage skill families: debugging, browser automation,
# and performance tooling — surfaced so every client can pick them without a
# 22k-file search. The curated jpeetz--* set already covers browser automation,
# frontend, performance and hardening by explicit filename.
SPEED_PATTERNS = (
    "jpeetz--*.md",
    "agent--team-debugger.md",
    "agent-teams--parallel-debugging.md",
    "agent-teams--parallel-feature-development.md",
    "python-development--python-performance-optimization.md",
)

PROFILES: dict[str, tuple[str, ...]] = {
    "core": CURATED_PATTERNS,
    "quality": CURATED_PATTERNS + QUALITY_PATTERNS + TOP_AGENT_PATTERNS + SPEED_PATTERNS,
}

DEFAULT_PROFILE = "core"

# Known remote skill sources for `--auto-download`. The URL is fetched and saved
# to the user's skill dir when a requested name is not already in the local bank.
# These are best-effort plugin companions; verify the URL before trusting it.
REMOTE_SKILL_SOURCES: dict[str, str] = {
    "rtk": "https://raw.githubusercontent.com/rtk-ai/rtk/main/skills/rtk.md",
    "graphify": "https://raw.githubusercontent.com/Graphify-Labs/graphify/main/skills/graphify.md",
    "omniroute": "https://raw.githubusercontent.com/diegosouzapw/OmniRoute/main/skills/omniroute.md",
}

TARGETS: dict[str, Callable[[], Path]] = {
    "claude": lambda: Path.home() / ".claude" / "skills",
    "codex": lambda: Path.home() / ".codex" / "skills",
    "qwen": lambda: Path.home() / ".qwen" / "skills",
    "opencode": lambda: Path.home() / ".config" / "opencode" / "skills",
}


def CONTINUE_PROMPTS() -> Path:
    """Return path to the .continue/prompts directory."""
    return Path.home() / ".continue" / "prompts"


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    source: Path


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse the simple `key: value` frontmatter used by the library."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    header = text[3:end].strip("\n")
    body = text[end + 4 :].lstrip("\n")
    meta: dict[str, str] = {}
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip("\"'")
    return meta, body


def slugify(value: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return name[:64] or "skill"


def load_skill(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8", errors="replace")
    meta, body = split_frontmatter(text)
    name = slugify(meta.get("name") or path.stem.split("--")[-1])
    description = meta.get("description") or meta.get("title") or f"Skill from {path.name}"
    description = " ".join(description.split())
    return Skill(name=name, description=description[:600], body=body.strip() + "\n", source=path)


def curated_paths(source: Path | None = None, profile: str = DEFAULT_PROFILE) -> list[Path]:
    patterns = PROFILES.get(profile)
    if patterns is None:
        raise ValueError(f"unknown profile: {profile}")
    root = source or PROJECT_ROOT / SKILL_DIR
    found: list[Path] = []
    for pattern in patterns:
        found.extend(sorted(root.glob(pattern)))
    # The local prompt templates are already curated and short.
    config = LOCAL_AI_ROOT / "config" / "skills"
    if config.is_dir():
        found.extend(sorted(config.glob("*.md")))
    return found


def load_curated(source: Path | None = None, profile: str = DEFAULT_PROFILE) -> list[Skill]:
    skills: list[Skill] = []
    seen: set[str] = set()
    for path in curated_paths(source, profile):
        skill = load_skill(path)
        name = skill.name
        suffix = 2
        while name in seen:
            name = f"{skill.name}-{suffix}"
            suffix += 1
        if name != skill.name:
            skill = Skill(name, skill.description, skill.body, skill.source)
        seen.add(name)
        skills.append(skill)
    return skills


def render_skill(skill: Skill) -> str:
    return f"---\nname: {skill.name}\ndescription: {skill.description}\n---\n\n{skill.body}"


def safe_skill_name(name: str) -> str:
    """Refuse a skill name that would escape the directory it is written to."""
    candidate = Path(name)
    if (
        not name
        or "\x00" in name
        or "/" in name
        or "\\" in name
        or candidate.is_absolute()
        or ".." in candidate.parts
    ):
        raise ValueError(f"unsafe skill name: {name!r}")
    return name


def install_skill(skill: Skill, target: Path) -> Path:
    folder = target / safe_skill_name(skill.name)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "SKILL.md"
    path.write_text(render_skill(skill), encoding="utf-8")
    return path


def install_continue_prompt(skill: Skill, target: Path | None = None) -> Path:
    folder = target or CONTINUE_PROMPTS()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safe_skill_name(skill.name)}.prompt"
    path.write_text(render_skill(skill), encoding="utf-8")
    return path


def install(
    targets: str | list[str] = "all",
    source: Path | None = None,
    names: list[str] | None = None,
    include_all: bool = False,
    project: Path | None = None,
    dry_run: bool = False,
    auto_download: bool = False,
) -> dict[str, list[str]]:
    """Install skills. Returns target -> installed paths."""
    if include_all:
        root = source or PROJECT_ROOT / SKILL_DIR
        paths = sorted(root.glob("*.md"))
        skills = [load_skill(path) for path in paths]
    else:
        skills = load_curated(source)
    if names:
        wanted = {slugify(name) for name in names}
        skills = [skill for skill in skills if skill.name in wanted]
        found = {skill.name for skill in skills}
        for name in names:
            slug = slugify(name)
            if slug in found:
                continue
            candidate = _find_skill_file(name, slug)
            if candidate is None and auto_download:
                candidate = _auto_fetch(name, slug)
            if candidate is not None:
                skills.append(load_skill(candidate))
                found.add(slug)

    selected = (
        ["continue", *TARGETS]
        if targets == "all"
        else ([targets] if isinstance(targets, str) else list(targets))
    )
    result: dict[str, list[str]] = {}
    for key in selected:
        if key == "continue":
            continue
        if key not in TARGETS:
            continue
        folder = TARGETS[key]()
        installed: list[str] = []
        for skill in skills:
            if not dry_run:
                installed.append(str(install_skill(skill, folder)))
        result[key] = installed

    if "continue" in selected:
        installed = []
        for skill in skills:
            if not dry_run:
                installed.append(str(install_continue_prompt(skill)))
        result["continue"] = installed

    if project is not None:
        result["project"] = install_project(project, skills, dry_run=dry_run)
    return result


def _index_block(skills: list[Skill]) -> str:
    lines = [
        INDEX_START,
        "## Sovereign skills",
        "",
        "Curated skills installed by `sovereign skills install`. Invoke one by name",
        "or let the client pick it from the description.",
        "",
    ]
    for skill in skills:
        lines.append(f"- **{skill.name}** — {skill.description}")
    lines.append(INDEX_END)
    return "\n".join(lines)


def upsert_index(path: Path, skills: list[Skill]) -> Path:
    block = _index_block(skills)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = ""
    if INDEX_START in text and INDEX_END in text:
        start = text.index(INDEX_START)
        end = text.index(INDEX_END) + len(INDEX_END)
        updated = text[:start] + block + text[end:]
    else:
        updated = (text.rstrip() + "\n\n" if text.strip() else "") + block + "\n"
    path.write_text(updated, encoding="utf-8")
    return path


def install_project(
    project: Path,
    skills: list[Skill] | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Project-level skills plus the shared index files clients read."""
    target = project.expanduser().resolve()
    if not target.is_dir():
        raise ValueError(f"not a directory: {target}")
    skills = skills or load_curated()
    written: list[str] = []
    for folder_name in ("claude", "codex", "qwen", "opencode"):
        for skill in skills:
            if not dry_run:
                written.append(str(install_skill(skill, target / f".{folder_name}" / "skills")))
    if not dry_run:
        for index_name in ("AGENTS.md", "CLAUDE.md", "QWEN.md"):
            written.append(str(upsert_index(target / index_name, skills)))
    return written


# The short list an agent brief carries. The full curated set (45 skills) would
# overwhelm a client's context, so the brief names only the ones every coding
# task needs. `sovereign skills index` regenerates the managed block from here.
BRIEF_SKILLS: tuple[str, ...] = (
    "using-agent-skills",
    "ponytail",
    "spec-driven-development",
    "planning-and-task-breakdown",
    "incremental-implementation",
    "test-driven-development",
    "debugging-and-error-recovery",
    "code-review-and-quality",
    "code-simplification",
    "security-and-hardening",
    "api-and-interface-design",
    "performance-optimization",
    "observability-and-instrumentation",
    "documentation-and-adrs",
    "git-workflow-and-versioning",
)


def brief_skills(source: Path | None = None) -> list[Skill]:
    """The brief's skills, in ``BRIEF_SKILLS`` order, found in the library."""
    pool = {skill.name: skill for skill in load_curated(source or (PROJECT_ROOT / SKILL_DIR))}
    return [pool[name] for name in BRIEF_SKILLS if name in pool]


def profile_signature(
    profile: str = DEFAULT_PROFILE, source: Path | None = None
) -> tuple[Any, ...]:
    """Identity of the profile files, for caches that embed their descriptions."""
    paths = curated_paths(source, profile)
    parts = []
    for path in paths:
        try:
            stat = path.stat()
            parts.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            parts.append((str(path), -1, -1))
    return tuple(parts)


def installed_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for key, getter in TARGETS.items():
        folder = getter()
        counts[key] = len(list(folder.glob("*/SKILL.md"))) if folder.is_dir() else 0
    prompts = CONTINUE_PROMPTS()
    counts["continue"] = len(list(prompts.glob("*.prompt"))) if prompts.is_dir() else 0
    return counts


def _find_skill_file(name: str, slug: str) -> Path | None:
    """The library file for a name, checked against the skill roots.

    The name is compared by slug but resolved as a path, so it has to be
    checked first: "../../../../tmp/secret" must not read a file outside the
    library.
    """
    for root in skill_roots():
        for candidate_name in (name, slug):
            candidate = resolve_skill_path(root, candidate_name)
            if candidate is not None and candidate.is_file():
                return candidate
    return None


def _download_url(slug: str) -> str | None:
    """Best-effort remote URL for a missing skill slug."""
    return REMOTE_SKILL_SOURCES.get(slug)


def download_skill(slug: str, url: str | None = None, timeout: float = 30.0) -> Path:
    """Fetch a skill markdown and save it to the user's skill directory.

    ``url`` overrides the registry. The path is checked for traversal before
    any write. Returns the path written.
    """
    target_url = url or _download_url(slug)
    if not target_url:
        raise ValueError(f"no remote source known for skill {slug!r}")
    root = ensure_skills_dir()
    path = resolve_skill_path(root, slug)
    if path is None:
        raise ValueError(f"unsafe skill name: {slug!r}")
    try:
        response = httpx.get(target_url, timeout=timeout, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"download failed for {slug}: {exc}") from exc
    text = response.text
    if not text.strip():
        raise RuntimeError(f"empty download for {slug}")
    if not text.startswith("---") and "#" not in text:
        raise RuntimeError(f"download for {slug} does not look like a skill")
    path.write_text(text, encoding="utf-8")
    return path


def _auto_fetch(name: str, slug: str) -> Path | None:
    """Try to download a missing skill into the user dir."""
    url = _download_url(slug) or _download_url(name)
    if not url:
        return None
    try:
        return download_skill(slug, url=url)
    except (RuntimeError, ValueError):
        return None


def get_skill(name: str, auto_download: bool = False) -> Skill | None:
    """Find a skill in the curated set or anywhere in the 22k library.

    With ``auto_download`` the local bank is searched first; if the skill is
    missing, a known remote source is fetched into the user skill directory.
    """
    wanted = slugify(name)
    for skill in load_curated():
        if skill.name == wanted or skill.name == name:
            return skill
    candidate = _find_skill_file(name, wanted)
    if candidate is None and auto_download:
        candidate = _auto_fetch(name, wanted)
    return load_skill(candidate) if candidate is not None else None
