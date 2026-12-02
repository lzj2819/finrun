# Repository Guidelines

## Project Structure & Module Organization

FinRun is a financial-report research and monitoring runtime for mainland Chinese A-share nonfinancial companies. Go manages tasks, budgets, persistence, and Docker execution; Python handles data acquisition, agent workflows, and financial calculations.

- `cmd/`: Go executable entry points; `internal/`: runtime, APIs, task storage, artifacts, and sandbox management, with colocated Go tests.
- `python/finrun_agent`, `finrun_data`, `finrun_tools`, and `finrun_worker`: Python components.
- `tests/python/`: Python unit and contract tests; `contracts/`: JSON schemas and fixtures shared across components.
- `deploy/`: Dockerfiles, Compose definitions, and Python dependency lists; `scripts/`: setup, services, and validation utilities.
- `docs/`: architecture, ADRs, deployment instructions, and validation evidence. Follow `docs/PRD.md` for product scope and `docs/STATUS.md` for current implementation status.

## Build, Test, and Development Commands

Run from the repository root in PowerShell:

```powershell
./scripts/bootstrap-go.ps1
./scripts/go.ps1 build ./...
./scripts/go.ps1 test ./...
./scripts/go.ps1 vet ./...
python -m unittest discover -s tests/python -p 'test_*.py'
python scripts/history_services.py status
python scripts/history_services.py restart
python scripts/history_services.py cleanup
```

Bootstrap installs the repository-local Go toolchain; the wrapper configures local caches. Build, test, and vet check Go packages. Python uses standard-library `unittest`. The history service entry manages the current local application at `http://127.0.0.1:8080`, requiring Docker Desktop Linux containers and prepared images. Use `status` before `restart` or `cleanup`; cleanup retains database, report, and cache volumes. `stage7_services.py` is retained as a shared base module, not a separate production entry. Consult `docs/DEMO.md` and `docs/ARCHIVE.md`.

## Coding Style & Naming Conventions

Format Go with `gofmt`; use idiomatic package names and exported identifiers. Follow existing Python style: four-space indentation, `snake_case` functions/modules, `PascalCase` classes, and descriptive type annotations. Keep shared protocol changes consistent with schemas and fixtures. No repository-wide Python formatter configuration is established.

## Testing Guidelines

Name Go tests `*_test.go` and Python tests `test_*.py`. Add regression coverage for changed financial semantics, ownership checks, lifecycle transitions, and protocol validation. No numeric coverage threshold is established. Report dependency skips explicitly; distinguish host tests, real PostgreSQL/Docker checks, mocked models, and live-source/model evidence. Record relevant validation in `docs/VALIDATION.md` without overstating results.

## Commit & Pull Request Guidelines

This checkout has no Git metadata, so historical commit conventions cannot be verified. Use concise imperative commit subjects. PRs should describe behavior changes, relevant issues, commands/results, and limitations; include screenshots for UI changes and update affected ADRs or contracts.

## Security & Configuration

Keep credentials in private `.env` or ignored local configuration; leave example keys empty. Never commit access tokens, private validation configuration, or raw secrets. Preserve explicit `sample` versus `online` provenance and existing third-party notices.

## Communication Guidelines

每次回答用户时，都使用逻辑清晰、简单明了的语言。
