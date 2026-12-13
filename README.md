# AISB Workspace

An interface for working through the [AI Security Bootcamp](https://www.aisb.dev/) labs:
instructions and runnable code in one document, with a built-in assistant that explains
before it fixes.

A lab is a plain Python file (see [docs/FILE-FORMAT.md](docs/FILE-FORMAT.md)), so it also
runs in VS Code without Workspace and versions cleanly in git.

## Running a lab

```bash
uv run aisb-workspace path/to/day2_answers.py
```

Workspace prints a link that contains an access token; open it in a browser. It listens on
this machine only, so on a remote machine forward the port over SSH first (VS Code
Remote-SSH does this automatically). On a shared machine each participant gets the next
free port.

The lab's code runs in the Python environment named in the lab file, the active virtual
environment, or the one given with `--python`. That environment needs the `ipykernel` package.

## The assistant

The built-in assistant is [Claude Code](https://docs.claude.com/en/docs/claude-code), so the
machine needs Claude Code credentials (a login, or the `ANTHROPIC_*` environment variables).
It defaults to Claude Opus at medium effort; change that with `--model` and `--effort`, or
run without it with `--no-assistant`.

It acts as a mentor: it explains first and edits only when asked. Its edits to the lab are
marked for review and can be reverted. It can read files, run commands and read the web as
the participant could, but it is told to keep every action on this machine and to treat the
internet as read-only, and obvious remote actions such as `git push` are refused.

This repository is a proof of concept under active development. See [AGENTS.md](AGENTS.md)
for the principles behind it and how to work on it.
