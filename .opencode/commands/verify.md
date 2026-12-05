---
description: Run verification loop to validate implementation - build, typecheck, lint, test, security
---

# Verify Command

Run verification loop to validate the implementation: $ARGUMENTS

## Your Task

Execute comprehensive verification following the ECC verification loop:

1. **Build Check**: `make build` - verify wheel/sdist builds successfully
2. **Type Check**: `make typecheck` or `mypy src/` - verify type annotations are correct
3. **Lint**: `make lint` - verify no linting errors (ruff check)
4. **Format Check**: `make format && ruff format --check .` - verify code is formatted
5. **Unit Tests**: `make test` - run test suite
6. **Integration Tests**: `make test-all` - run integration tests (optional, local services)
7. **Coverage Check**: `make coverage` - verify 80%+ coverage
8. **Security Scan**: Check for hardcoded secrets, validate inputs

## Verification Checklist

### Code Quality
- [ ] No type errors (mypy passes)
- [ ] No lint warnings (ruff check passes)
- [ ] No console.log/print statements in production code
- [ ] Functions < 50 lines (per coding standards)
- [ ] Files < 800 lines (per coding standards)
- [ ] No hardcoded secrets or API keys

### Tests
- [ ] All tests passing (`make test`)
- [ ] Coverage >= 80% (`make coverage`)
- [ ] Edge cases covered (empty, None, invalid inputs)
- [ ] Error conditions tested (exceptions, failures)
- [ ] Integration tests for API endpoints (if applicable)

### Security
- [ ] No hardcoded secrets in source code
- [ ] All user inputs validated with pydantic/zod
- [ ] No SQL injection risks (parameterized queries)
- [ ] No XSS vulnerabilities (sanitized HTML output)
- [ ] Authentication/authorization verified

### Build & Deployment
- [ ] Build succeeds (`make build`)
- [ ] Wheel/sdist artifacts created
- [ ] Dependencies up to date (`make audit`)

## Verification Report

### Summary
- Status: PASS / FAIL
- Score: X/Y checks passed

### Details
| Check | Status | Notes |
|-------|--------|-------|
| Build | PASS:/FAIL: | [details] |
| Typecheck | PASS:/FAIL: | [details] |
| Lint | PASS:/FAIL: | [details] |
| Format | PASS:/FAIL: | [details] |
| Tests | PASS:/FAIL: | [details] |
| Coverage | PASS:/FAIL: | XX% (target: 80%) |
| Security | PASS:/FAIL: | [issues found] |

### Action Items
[If FAIL, list what needs to be fixed]

---

**NOTE**: Verification loop should be run before every commit and PR. Use `make quality` for full verification including security audit.