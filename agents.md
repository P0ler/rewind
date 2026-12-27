# Instructions for agents

- Read `context.md`, `flow.md` and `plan.md` first.
- Commit about every 5 minutes or 30 lines, whichever comes first. Push to `origin` after every 5 commits.
- Keep `agents.md`, `flow.md`, `README.md`, `context.md` and `plan.md` up to date with each change.
- Never commit `.venv/`, `data/`, keys, tokens or recordings.
- Test with made-up data (`python -m rewind demo`). Do not inspect real screen recordings.
- Tests: install `requirements-dev.txt`, then `.venv\Scripts\python.exe -m pytest -q`
- Parallel agents get separate files and do not run git.
