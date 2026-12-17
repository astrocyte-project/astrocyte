# Contributing to Astrocyte

Thank you for your interest in contributing to Astrocyte! This document provides guidelines and information for contributors.

## Code of Conduct

This project follows a code of conduct to ensure a welcoming environment for all contributors. Please read and follow our [Code of Conduct](CODE_OF_CONDUCT.md).

## How to Contribute

### Development Setup

1. **Prerequisites**
   - Python 3.12+
   - Docker and Docker Compose
   - Git

2. **Clone and Setup**
   ```bash
   git clone https://github.com/astrocyte-project/astrocyte.git
   cd astrocyte
   make install   # uv sync + npm ci + pre-commit install
   ```

   See [docs/development.md](docs/development.md) for the full development
   guide, the CI jobs, and a troubleshooting reference. `uv` manages the
   Python 3.14 interpreter for you — no system Python 3.14 is required.

3. **Development Workflow**
   ```bash
   # Create a feature branch
   git checkout -b feat/your-feature-name

   # Make your changes
   # Run tests
   # Commit with conventional commit format
   git commit -m "feat: add amazing feature"

   # Push and create PR
   git push origin feat/your-feature-name
   ```

### Branch Naming Conventions

- `feat/` - New features
- `fix/` - Bug fixes
- `docs/` - Documentation changes
- `chore/` - Maintenance tasks
- `refactor/` - Code refactoring
- `test/` - Testing related changes

### Commit Message Format

We use [Conventional Commits](https://conventionalcommits.org/) format:

```
type(scope): description

[optional body]

[optional footer]
```

Examples:
- `feat: add user authentication`
- `fix(api): resolve memory leak in health checks`
- `docs: update installation guide`

### Pull Request Process

1. **Create a PR** from your feature branch to `main`
2. **PR Title** should follow conventional commit format
3. **PR Description** should include:
   - What changes were made
   - Why the changes were needed
   - How to test the changes
   - Any breaking changes
4. **CI Checks** must pass
5. **Code Review** is required
6. **Squash Merge** is preferred

### Code Style

- **Python**: linted and formatted with [ruff](https://docs.astral.sh/ruff/)
  (line length 88), type-checked with mypy (strict). Run `make fmt`.
- **TypeScript/JavaScript**: ESLint + Prettier (`cd web && npm run lint`).
- **Documentation**: Use Markdown with consistent formatting.

Run `make check` before pushing — it mirrors the CI gates. Pre-commit hooks
(`pre-commit install`, included in `make install`) run the same checks on every
commit. **All CI checks must pass** before a PR can merge to `main`.

### Testing

- Write unit tests for new features
- Ensure all existing tests pass
- Test both happy path and error scenarios
- Include integration tests where appropriate

### Documentation

- Update documentation for any user-facing changes
- Include docstrings for Python functions
- Keep README.md up to date

## Issues, labels & triage

Day-to-day development, and the planning with it, happens on the maintainer's
GitLab; see [docs/project-management.md](docs/project-management.md) for the
full picture (kinds of work, labels, milestones, and the board). Issues and pull
requests opened on GitHub are welcome: they are read, and moved across by hand
when they lead to work, so expect a slower answer there.

**Filing an issue on GitLab:** pick the template that matches the *kind* of
work (Epic, Feature, Task, Spike, Bug or ADR). The template sets the kind
label.

<a name="issue-triage-checklist"></a>
**Issue triage checklist** — a triaged issue has:

- [ ] a **kind** label (`epic`, `type:feature`, `type:task`, `type:spike` or `type:bug`);
- [ ] a **milestone** (v0.2–v1.0) — or the `backlog` label if unscheduled;
- [ ] one or more **`component:*`** labels (on merge requests, from `pm mr-labels`);
- [ ] a **`phase-*`** label if it maps to a roadmap phase;
- [ ] a link to its **parent epic**, where relevant;
- [ ] an **`effort:`** label (`XS` … `XL`) once it enters active planning.

The full label set is in [`.gitlab/project.yml`](.gitlab/project.yml).

## Architecture Decisions

For significant changes, please document architectural decisions using Architecture Decision Records (ADRs). Create a new ADR in [`docs/adr/`](docs/adr/) following the [template](docs/adr/template.md). See [ADR-009](docs/adr/ADR-009-project-management.md) for how project management itself is run.

## Security

- Report security vulnerabilities via [SECURITY.md](SECURITY.md)
- Do not commit sensitive information
- Use secure coding practices

## Getting Help

- **Issues**: Use GitHub issues for bugs and feature requests
- **Discussions**: Use GitHub discussions for questions and general discussion
- **Documentation**: Check the [docs/](docs/) directory

## Recognition

Contributors are recognized in our release notes and on our website. Thank you for helping make Astrocyte better!
