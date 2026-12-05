---
description: Create implementation plan with detailed phases, risks, and TDD integration
agent: planner
subtask: true
---

# Plan Command

Create a comprehensive implementation plan for: $ARGUMENTS

## Your Task

1. **Analyze the Request** - Understand the feature, bug fix, or refactoring scope
2. **Review Existing Patterns** - Find similar implementations in the codebase
3. **Create Phased Plan** - Break into logical phases (Foundation → Core → Polish)
4. **Integrate TDD Workflow** - For each phase, identify test targets and implementation steps
5. **Identify Risks** - Surface blockers, dependencies, and edge cases
6. **Get Confirmation** - MUST receive explicit user approval before proceeding

## Output Format

### Requirements Restatement
[Clear, concise restatement of what will be built, including user stories or acceptance criteria]

### Architecture Context
[What existing code does this touch? What patterns/conventions to follow?]

### Implementation Phases

**Phase 1: Foundation**
- Tests (TDD): What tests to write first (RED state)
- Implementation: Minimal code to pass tests (GREEN state)  
- Files: Expected file paths

**Phase 2: Core Features**
- Tests: Additional test scenarios
- Implementation: Feature-complete code
- Integration points with other components

**Phase 3: Polish & Verification**
- Edge cases and error handling
- Final tests and coverage
- Manual verification steps

### TDD Integration
For each phase, specify:
- **Test files** to create/modify
- **Test commands** to run
- **Expected outcomes** for RED/GREEN phases

### Dependencies
[List external dependencies, APIs, services, and files that must exist]

### Risks & Mitigations
- **HIGH** (Critical): [Risks that could block implementation → Mitigation strategy]
- **MEDIUM**: [Moderate risks → How to address]
- **LOW**: [Minor concerns → Awareness items]

### Estimated Complexity
[HIGH/MEDIUM/LOW with rough time estimates]

### Success Criteria
- [ ] All tests pass with 80%+ coverage
- [ ] Build succeeds without errors
- [ ] Manual verification completed
- [ ] Code follows project conventions

**WAITING FOR CONFIRMATION**: Proceed with this plan? (yes/proceed/approve/modifications)

---

**CRITICAL**: Do NOT write any code until the user explicitly confirms with "yes", "proceed", "approve", or similar affirmative response. The plan document will be saved to `tasks/plan.md` for reference during implementation.
