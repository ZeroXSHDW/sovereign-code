---
description: Enforce TDD workflow with 80%+ coverage
agent: tdd-guide
subtask: true
---

# TDD Command

Implement the following using strict test-driven development: $ARGUMENTS

## TDD Cycle (MANDATORY)

```
RED → GREEN → REFACTOR → REPEAT
```

1. **RED**: Write a failing test FIRST
2. **GREEN**: Write minimal code to pass the test
3. **REFACTOR**: Improve code while keeping tests green
4. **REPEAT**: Continue until feature complete

## Your Task

### Step 1: Define Types & Scaffold (SCAFFOLD)
- Define Python type hints for inputs/outputs using `typing` module
- Create function/class signatures with `raise NotImplementedError` for unimplemented methods
- Identify existing patterns in `src/sovereign_code/` to follow

### Step 2: Write Failing Tests (RED)
- Write tests that exercise the interface using pytest
- Include happy path, edge cases (empty, None, invalid), and error conditions
- Run tests - verify they FAIL for the intended missing implementation
- **Checkpoint**: Git commit with `test: add reproducer for [feature]`

### Step 3: Implement Minimal Code (GREEN)
- Write just enough code to make tests pass
- No premature optimization or over-engineering
- Run tests - verify they PASS
- **Checkpoint**: Git commit with `fix: implement [feature]`

### Step 4: Refactor (IMPROVE)
- Extract constants, improve naming, remove duplication
- Run tests - verify they still PASS
- **Checkpoint**: Optional commit with `refactor: clean up after [feature]`

### Step 5: Check Coverage
- Target: 80% minimum (project standard)
- 100% for security-critical code paths
- Add more tests if coverage gaps found
- Run: `make coverage` to verify

## Coverage Requirements

| Code Type | Minimum |
|-----------|---------|
| Standard code | 80% |
| Security-critical code | 100% |
| Financial/business logic | 100% |

## Test Types to Include

- **Unit Tests**: Individual functions (`tests/test_*.py`)
- **Edge Cases**: Empty, None, max/min values, invalid inputs
- **Error Conditions**: Exception handling, network failures
- **Integration Tests**: API endpoints (marked with `@pytest.mark.integration`)

---

**MANDATORY**: Tests must be written BEFORE implementation. Never skip the RED phase.
