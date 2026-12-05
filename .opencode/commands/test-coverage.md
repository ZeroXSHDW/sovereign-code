---
description: Analyze and improve test coverage with detailed gap analysis and targeted test generation
agent: tdd-guide
subtask: true
---

# Test Coverage Command

Analyze test coverage and identify gaps: $ARGUMENTS

## Your Task

1. **Run coverage report**: Execute test suite with coverage instrumentation
2. **Analyze results** - Identify low coverage areas and uncovered lines
3. **Prioritize gaps** - Critical code (auth, payments) first, then business logic
4. **Generate missing tests** - For uncovered code paths and edge cases

## Coverage Targets

| Code Type | Target | Priority |
|-----------|--------|----------|
| Security/Auth | 100% | Critical |
| Financial/Business Logic | 100% | Critical |
| API Endpoints | 90% | High |
| Core Business Logic | 90% | High |
| Utilities/Helpers | 80% | Medium |
| UI Components | 70% | Medium |

## Coverage Report Analysis

### Summary
```
File           | % Stmts | % Branch | % Funcs | % Lines | Coverage
---------------|---------|----------|---------|---------|----------
All files      |   XX    |    XX    |   XX    |   XX    |   XX%
```

### Low Coverage Files (Prioritized)
[Files below target, ordered by criticality]

### Uncovered Lines
[Specific lines needing tests, with context]

## Test Generation Framework

For each uncovered area:

### [Function/Component Name]
- **Location**: `src/path/file.ts:123`
- **Type**: [unit/integration/security/etc]
- **Risk Level**: [Critical/High/Medium/Low]
- **Coverage Gap**: [description of missing coverage]

**Suggested Tests**:
```typescript
describe('functionName', () => {
  it('should handle [normal case]', () => {
    // Happy path test
  })

  it('should handle [edge case 1]', () => {
    // Edge case: empty input, None, max/min values
  })

  it('should handle [edge case 2]', () => {
    // Edge case: invalid type, network failure
  })

  it('should error when [error condition]', () => {
    // Error case test
  })
})
```

## Coverage Improvement Plan

### Critical (Add Immediately)
- [ ] file1.ts - Authentication/Authorization
- [ ] file2.ts - Payment/Transaction processing
- [ ] file3.ts - Data validation/security-critical logic

### High (Add This Sprint)
- [ ] file4.ts - API endpoint handlers
- [ ] file5.ts - Core business logic
- [ ] file6.ts - External service integrations

### Medium (Add When Touching File)
- [ ] file7.ts - Utility functions
- [ ] file8.ts - Helper functions
- [ ] file9.ts - Non-critical components

### Low (Technical Debt)
- [ ] file10.ts - Simple getter/setter methods
- [ ] file11.ts - Logging/debugging code

## Test Types to Include

### Unit Tests
- Individual functions and utilities
- Pure functions with deterministic outputs
- Helper and utility methods
- Mock external dependencies consistently

### Integration Tests
- API endpoint request/response cycles
- Database operations (with fixtures)
- Service interactions
- Authentication flows

### Security Tests
- Input validation edge cases
- SQL injection attempts (parameterized queries)
- XSS payloads (sanitized HTML)
- Authentication bypass attempts
- Authorization boundary checks

## Coverage Command Matrix

| Runner | Coverage Command | Watch Mode | Coverage Output |
|--------|------------------|------------|-----------------|
| npm | `npm test -- --coverage` | `--watch` | `coverage/` |
| pnpm | `pnpm test --coverage` | `--watch` | `coverage/` |
| yarn | `yarn test --coverage` | `--watch` | `coverage/` |
| bun | `bun test --coverage` | `--watch` | `coverage/` |

## Coverage Thresholds by Test Type

| Test Type | Coverage Target | Rationale |
|-----------|-----------------|-----------|
| Security tests | 100% | Security vulnerabilities hide in gaps |
| Business logic | 100% | Data integrity is critical |
| API endpoints | 95%+ | Public interfaces need thorough testing |
| UI components | 80%+ | Test user interactions and edge cases |
| Utilities | 90% | Helper functions often have edge cases |
| Error paths | 100% | Error handling must be verified |

## Gap Analysis Checklist

- [ ] No hardcoded secrets (API keys, tokens, passwords)
- [ ] All user inputs validated with schemas
- [ ] File uploads restricted (size, type, extension)
- [ ] SQL injection prevention (parameterized queries)
- [ ] XSS prevention (sanitized HTML output)
- [ ] CSRF protection enabled
- [ ] Authentication/authorization verified
- [ ] Rate limiting on all endpoints
- [ ] Error messages don't leak sensitive data

## Artifact Locations

- Coverage report: `coverage/lcov-report/index.html`
- Coverage JSON: `coverage/coverage-summary.json` or `coverage/coverage-final.json`
- Test results: `coverage/test-results.xml`
- HTML coverage: Generated in `coverage/` directory

---

**IMPORTANT**: Coverage is a metric to guide testing, not a goal. Focus on meaningful tests that verify correct behavior, especially for security and business-critical code. 80% coverage is a minimum standard, but 100% coverage of security/auth/financial code paths is mandatory.