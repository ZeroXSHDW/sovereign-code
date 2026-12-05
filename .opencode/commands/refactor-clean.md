---
description: Remove dead code and consolidate duplicates
agent: refactor-cleaner
subtask: true
---

# Refactor Clean Command

Analyze and clean up the codebase: $ARGUMENTS

## Your Task

1. **Detect dead code** using analysis tools
2. **Identify duplicates** and consolidation opportunities
3. **Safely remove** unused code with documentation
4. **Verify** no functionality broken

## Detection Phase

### Run Analysis Tools

```bash
# Find unused imports and variables
make lint

# Find potentially unused code (manual review needed)
ruff crate --unused-constants --unused-functions src/

### Manual Checks

- Unused functions (no callers) - search with `rg "function_name"`
- Unused variables (prefixed with `_` intentionally)
- Unused imports
- Commented-out code
- Unreachable code blocks
- Dead test files

## Removal Phase

### Before Removing

1. **Search for usage** - grep, find references
2. **Check exports** - might be used externally
3. **Verify tests** - no test depends on it
4. **Document removal** - git commit message

### Safe Removal Order

1. Remove unused imports first
2. Remove unused private functions
3. Remove unused exported functions
4. Remove unused types/interfaces
5. Remove unused files

## Consolidation Phase

### Identify Duplicates

- Similar functions with minor differences
- Copy-pasted code blocks
- Repeated patterns

### Consolidation Strategies

1. **Extract utility function** - for repeated logic
2. **Create base class/dataclass** - for similar classes
3. **Use higher-order functions** - for repeated patterns
4. **Create shared constants** - for magic values

## Verification

After cleanup:

1. `make test` - all tests pass
2. `make coverage` - coverage still meets requirements (80% min)
3. `make lint` - no new lint errors
4. Manual smoke test - features work
5. `make typecheck` - type checking passes

## Report Format

```
Dead Code Analysis
==================

Files Analyzed: src/sovereign_code/

Removed:
- `file.py`: `function_name` (unused function)
- `utils.py`: `helper_function` (no callers)

Consolidated:
- `format_date()` and `format_date_time()` → `date_utils.format()`

Remaining (manual review needed):
- `old_module.py`: potentially unused, verify with team
```

---

**CAUTION**: Always verify before removing. When in doubt, ask or add `# TODO: verify usage` comment.
