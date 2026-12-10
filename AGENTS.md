# Repository Guidelines

## Project Structure & Module Organization

- `node_ai/` contains the workspace CLI, services, provider adapters, and workflows. Browser visualization assets and evaluation data live in `node_ai/assets/`.
- `repl/` contains the interactive shell. Wire commands through `repl/handlers/` and keep reusable command logic in `repl/commands/`. `node_ai_repl.py` is the entry point and compatibility facade.
- `tools/` contains standalone graph and retrieval utilities. `scripts/` contains the PowerShell launcher for local models. See `docs/` for capability references and `tests_baseline/` for regression tests.

## Build, Test, and Development Commands

Use Python 3.10 or newer. Run these commands from the repository root.

- `python -m pip install -e '.[test]'` installs the project in editable mode with pytest. Add the `rag`, `tui`, or `anthropic` extra when working on those features.
- `python node_ai_repl.py` starts the interactive REPL. Add `--doctor` to check local configuration and graph paths.
- `python -m node_ai --help` lists workspace commands. An editable install also provides the `node-ai` command.
- `python -m pip wheel --no-deps --wheel-dir dist .` builds the project wheel into `dist/`.

## Coding Style & Naming Conventions

Use four spaces for Python indentation, `snake_case` for modules, functions, and variables, and `PascalCase` for classes. Use UTF-8 explicitly when reading or writing text files. Keep workspace CLI imports lightweight by loading optional dependencies where they are used.

## Testing Guidelines

Run `python -m pytest` to collect the baseline suite configured in `pyproject.toml`. For a focused run, use `python -m pytest tests_baseline/test_graph_access.py`. Name test files `test_*.py` and test functions or methods `test_*`. Follow nearby pytest or `unittest` examples. Cover changed behavior with temporary SQLite fixtures or mocked provider responses where applicable.

## Commit & Pull Request Guidelines

Use imperative commit subjects that name the affected behavior, such as `Fix Windows UTF-8 handling in graph visualization`. In pull requests, explain the user-facing change, list the checks you ran, link related issues when available, and include screenshots for visible UI changes.

## Configuration & Data Safety

Keep `.env` and credentials local. Document new variables in `.env.example`. Open source knowledge graphs read-only and keep writable runtime state under `state_dir`.
