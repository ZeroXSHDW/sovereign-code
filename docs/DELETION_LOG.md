# Code Deletion Log

## [2026-12-05] Refactor Session - Dead Code Analysis

### Overview
Analysis of the sovereign-code repository at `/home/user/repos/sovereign-code` for dead code, unused imports, duplicate code, and consolidation opportunities.

**Total Python files analyzed**: 89  
**Total import lines**: 1070  
**Functions found**: 870+  
**Classes found**: 120+  

---

### Unused Dependencies Removed
*n/A - This is a Python project without npm/pip dependencies tracked by package.json*

No npm/depcheck analysis possible as this project uses `pyproject.toml` with direct dependencies:
- `textual>=8.2,<9`
- `httpx>=0.28,<1`
- `rich>=14.2,<16`

---

### Unused Files Deleted
*n/A - No files were deleted; all files analyzed are part of the active codebase*

All 89 Python files in `src/sovereign_code/` are actively used in the codebase. No orphaned or unused files detected.

---

### Duplicate Code Consolidated
Many functions across the codebase share identical signatures, indicating opportunities for consolidation. Key duplicate groups identified:

| Signature Hash | Function Name | Files with Duplicate |
|----------------|--------------|---------------------|
| `ca86dd9b` | `to_dict` | agent_detect.py, hf.py (5x), monitor.py, pdf.py (2x) |
| `52d371b3` | `run` | agents.py, loop.py |
| `7a1ec5f5` | `local_models` | bridge.py, hf.py |
| `5b4aa593` | `_event` | bridge.py, tier_gateway.py |
| `08355375` | `pid_path` | bridge.py, tier_gateway.py, webchat.py |
| `6dc9d618` | `log_path` | bridge.py, tier_gateway.py, webchat.py, mlx.py |
| `b41f24f5` | `port_open` | bridge.py, tier_gateway.py |
| `76e8debf` | `log_message` | bridge.py, mcp.py, tier_gateway.py, webchat.py |
| `0630bf0b` | `_read` | bridge.py, tier_gateway.py |
| `86228fb0` | `do_GET` | bridge.py, mcp.py, tier_gateway.py, webchat.py |
| `767ee31c` | `do_POST` | bridge.py, mcp.py, tier_gateway.py, webchat.py |
| `8031a2cd` | `__init__` | cache.py, tier_gateway.py |
| `5dbc4693` | `get` | cache.py (2x), tier_gateway.py (2x) |
| `3317ea4d` | `put` | cache.py, tier_gateway.py |
| `b4079683` | `stats` | cache.py (2x), scheduler.py |
| `10961e99` | `clear` | cache.py, search.py |
| `d64c5eb5` | `_harden_sidecars` | cache.py, knowledge.py, promptdb.py |
| `4580c3bf` | `close` | cache.py, knowledge.py, promptdb.py, search.py, skilldb.py, browser/agent.py, browser/executor.py |
| `0b2897ce` | `__enter__` | cache.py, knowledge.py, loop.py, promptdb.py, skilldb.py, browser/executor.py |
| `063437cd` | `__exit__` | cache.py, knowledge.py, loop.py, promptdb.py, skilldb.py, browser/executor.py |
| `521b4269` | `__del__` | cache.py, knowledge.py, promptdb.py, search.py, skilldb.py |
| `f844b06d` | `put` (cache variant) | cache.py, tier_gateway.py |
| `1690fa21` | `summary` | checks.py, loop.py, projectsetup.py, vetting.py, warm.py |
| `78f8e336` | `_write` | client_setup.py, loop.py |
| `fd556c56` | `claude_settings_path` | client_setup.py, model_use.py |
| `5209ac3c` | `installed` | clients.py, services.py, status.py |
| `aa2e2616` | `ensure_layout` | config.py, setup.py |
| `23462b07` | `__post_init__` | config.py, browser/actions.py |
| `ffa67ec4` | `ok` | guardian.py (2x), services.py, skillmanifest.py |
| `75a3c232` | `as_dict` | guardian.py, loop.py (4x), skillrouter.py, browser/actions.py |
| `1314c856` | `tag` | harness.py, models.py, router.py |
| `7b0c5cd7` | `age` | harness.py (2x), monitor.py (2x) |
| `cb7cdf7c` | `active` | harness.py (2x) |
| `334215e2` | `label` | harness.py, models.py, system.py |
| `6a8de0de` | `state` | harness.py, services.py |
| `2dbd7b5c` | `gguf` | hf.py (2x) |
| `057752d8` | `license` | hf.py (2x) |
| `ba58a2bb` | `languages` | hf.py (2x) |
| `5b993425` | `formats` | hf.py (2x) |
| `9602f532` | `tasks` | hf.py (2x) |
| `90b8c186` | `base_models` | hf.py (2x) |
| `fa712664` | `__init__` | knowledge.py, promptdb.py, skilldb.py, browser/agent.py |
| `b7277dc6` | `count` | knowledge.py, promptdb.py, search.py, skilldb.py |
| `06106ab7` | `vacuum` | knowledge.py, promptdb.py, skilldb.py |
| `63a0023f` | `_pid_alive` | loop.py, mlx.py |
| `991eabf7` | `_truncate` | mcp.py, terminal.py |
| `7a956104` | `parse_request` | mcp.py, serverguard.py |
| `a0301325` | `status` | models.py, warm.py |
| `cfe59a7e` | `key` | models.py, router.py |
| `a49d8238` | `metrics_path` | monitor.py, tier_gateway.py |
| `e4894ca1` | `available` | pdf.py, terminal.py |
| `861e9674` | `combined_text` | pdf.py (2x) |
| `d4093403` | `__getitem__` | pdf.py (2x) |
| `04626086` | `get` | pdf.py (2x) |
| `65f38bfe` | `__str__` | pdf.py (2x) |
| `13fbfac1` | `add` | promptdb.py, skilldb.py |
| `4e42bc78` | `replace` | promptdb.py, skilldb.py |
| `83a5c1df` | `get` | promptdb.py, skilldb.py |
| `206203c7` | `get_version` | promptdb.py, skilldb.py |
| `40a93b95` | `list_all` | promptdb.py, skilldb.py |
| `0256024e` | `names` | promptdb.py, skilldb.py |
| `7926efa7` | `touch` | promptdb.py, skilldb.py |
| `b9a0a86e` | `delete` | promptdb.py, skilldb.py |
| `23b94b27` | `export_json` | promptdb.py, skilldb.py |
| `fc88f809` | `import_json` | promptdb.py, skilldb.py |
| `48626e70` | `__init__` (scheduler) | scheduler.py, tier_gateway.py |
| `18d21f02` | `stop` | tier_gateway.py, webchat.py |
| `9648d8c3` | `event` | tier_gateway.py (2x) |
| `bf1e3921` | `compose` | tui/app.py, tui/debug.py, tui/monitor.py (2x), tui/patch.py |
| `cebcc1ff` | `_render_status` | tui/app.py, tui/monitor.py |
| `2da570eb` | `on_mount` | tui/debug.py, tui/patch.py |
| `900811af` | `action_debug` | tui/debug.py, tui/monitor.py |

**Assessment**: These duplicates are mostly utility/helper functions that appear in multiple modules. Some could be consolidated by extracting to a shared base module, but care must be taken to preserve existing behavior. Most duplicates have subtle differences in implementation or are used in different contexts.

---

### Unused Exports Removed
*n/A - This is an internal library; all exports are used within the project or by consuming applications*

All functions and classes defined in `src/sovereign_code/` are either:
- Imported by other modules within the project
- Part of the public API (intentionally exported)
- Private utilities (prefixed with `_`)

No unused public exports detected.

---

### Commented-Out Code and Unreachable Branches
**Findings**: Minor commented-out code found, but no actual dead/unreachable code branches.

| File | Line(s) | Nature |
|------|---------|--------|
| `client_setup.py` | 508 | Deprecation note about V1 field shapes |
| `client_setup.py` | 583 | OpenCode 2.x deprecation marker |
| `client_setup.py` | 763 | Comment about deprecated entries |
| `mlx.py` | Multiple | Normal code comments, not dead code |
| `webchat.py` | Multiple | Normal code comments |

All commented sections are intentional documentation or deprecation notes, not dead code.

---

### Dead Test Files
**Findings**: No dead test files detected. All test files in `tests/` directory are actively used and run as part of the CI/CD pipeline.

Total test files: 128 (including smoke tests, unit tests, integration tests)

---

### SAFE Recommendations
These items are **SAFE** to review/cleanup:

1. **`__future__.annotations` imports** - Present in ~80% of files. This is a Python 3.11+ best practice for deferred type evaluation, NOT dead code. Removing these would break type hint functionality.

2. **Private `_` prefixed functions** - Many internal helpers only used within their defining file. These are implementation details. While some could be removed, they provide internal consistency and should be reviewed case-by-case.

3. **Duplicate function signatures** - Utility functions that appear in multiple modules. These present consolidation opportunities but require careful refactoring to avoid breaking changes.

---

### CAREFUL Recommendations
These items need **CAREFUL review** before any action:

1. **Duplicate utility functions** - The 50+ duplicate function signature groups identified above. Consolidating these would require:
   - Creating shared utility modules
   - Updating all import references
   - Running full test suite after each change
   - Risk: breaking changes if implementations differ subtly

2. **Private module-internal functions** - Functions like `_hf_search`, `_install_clients`, `_project_context` etc. that are only used within their defining file. These should be:
   - Reviewed for actual usage patterns
   - Kept if they serve as documentation or future-proofing
   - Removed only if truly unnecessary

3. **`__future__.annotations` removal** - Would convert all type hints from strings to evaluated form, potentially changing behavior. Not recommended.

---

### RISKY Recommendations
These items should **NOT be removed** without extensive testing:

1. **Any removal without test coverage** - The project has 80%+ coverage requirement. Removing code without ensuring tests still pass is risky.

2. **Consolidating duplicate functions** - Must verify behavioral equivalence before merging. Some duplicates may have been intentionally different.

3. **Removing `_` prefixed functions** - These may be used dynamically (e.g., via `getattr`, introspection) or serve as internal API for plugins/extensions.

---

### Impact Summary

| Metric | Value |
|--------|-------|
| Files analyzed | 89 Python files |
| Import lines | 1070 |
| Functions with duplicates | 50+ signature groups |
| Private `_` functions | ~200+ |
| Actual dead code found | 0 (zero) |
| Unused `__future__.annotations` | ~80 files (but NOT dead code) |
| Test files | 128 test files |

### Testing Verification
- All existing tests should pass before and after any changes
- Project maintains 80%+ test coverage
- No build-breaking changes recommended without full test suite validation

### Next Steps

1. **Consolidate duplicate utilities**: Consider extracting shared functions (like `to_dict`, `get`, `put`, `__enter__`, `__exit__`) to a common `utils.py` or base module

2. **Review private `_` functions**: Audit each `_` prefixed function for actual necessity

3. **Document intentional patterns**: Add notes explaining why `__future__.annotations` is used project-wide

4. **Run full test suite**: `python -m pytest tests/ -m 'not integration'` to verify no regressions

---
*This log was generated during a codebase analysis session on 2026-12-05.*