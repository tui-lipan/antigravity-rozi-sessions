# antigravity-rozi-sessions agent guide

## Mission

Tell rozi which conversation each Antigravity CLI (`agy`) pane is in, so restoring a session
reopens it. The repository is a rozi extension: a manifest and one supervised Python service.

## Commands

- Unit tests: `python3 -m unittest discover tests -p 'test_*.py'`
- Manifest validation: `rozi extensions check .`
- Whitespace check: `git diff --check`

## Workflow rules

- Use only rozi's documented CLI (`api describe`, `list-panes`, `agents report` without `--state`)
  and extension environment.
- Antigravity has no interface that names a client's conversation. The one thing read from it is
  which `presence/<id>.lock` file the pane's foreground process group holds open, through `/proc`
  or `lsof`. Never open, read, or change Antigravity's files, and never start `agy`.
- Never publish rows or report a state. rozi reads the pane's state from its screen.
- Set `ROZI_SESSION_INSTANCE` from the listed pane's `agent_ref` on every report, so a report reaches
  the pane it was listed in even if the window switched sessions since.
- Keep the service standard-library Python 3.10 with no third-party dependencies.
- Keep `README.md` in sync with behavior, settings, and `min_rozi`.
- Bump `version` in `extension.toml`, and `VERSION` in `bin/agy_sessions.py`, with every change
  users install: patch for a fix, minor for a feature or setting.
- Update this guide when durable repository conventions change.

## Commits

- Use Conventional Commits and include a DCO `Signed-off-by` trailer.
- Do not commit local configuration, credentials, runtime data, or `__pycache__`.
