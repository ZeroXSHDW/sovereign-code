---
description: Fix build and Python type errors with minimal changes
agent: build-error-resolver
subtask: true
---

# Build Fix Command

Fix build and Python errors with minimal changes: $ARGUMENTS

## Your Task

1. **Run type check**: `make typecheck` or `mypy src/`
2. **Run lint check**: `make lint`
3. **Collect all errors**
4. **Fix errors one by one** with minimal changes
5. **Verify each fix** doesn't introduce new errors
6. **Run final check** to confirm all errors resolved

## Approach

### DO:
- PASS: Fix type errors with proper type annotations
- PASS: Add missing imports
- PASS: Fix syntax errors
- PASS: Make minimal changes
- PASS: Preserve existing behavior
- PASS: Run `mypy` after each change

### DON'T:
- FAIL: Refactor code
- FAIL: Add new features
- FAIL: Change architecture
- FAIL: Use `Any` type (unless absolutely necessary)
- FAIL: Add `# type: ignore` comments
- FAIL: Change business logic

## Common Error Fixes

| Error | Fix |
|-------|-----|
| `Cannot find name 'X'` | Add missing import or definition |
| `Incompatible types in assignment` | Fix type annotation or cast |
| `Module 'X' has no attribute 'Y'` | Add correct import or fix attribute name |
| `Too few arguments for` | Fix function call with correct arguments |
| `Return value type` | Fix return type annotation or add return |
| `Union type` | Handle all possible cases or use `isinstance` check |

## Verification Steps

After fixes:
1. `make typecheck` - should pass with no errors
2. `make test` - tests should still pass
3. `make build` - build should succeed

---

**IMPORTANT**: Focus on fixing errors only. No refactoring, no improvements, no architectural changes. Get the build green with minimal diff.