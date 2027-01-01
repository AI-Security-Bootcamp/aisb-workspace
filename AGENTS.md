AI Security Bootcamp is an intense 1-week program for senior security professionals (ranging from technical experts to less technical professionals), focused on frontier AI Security.
This repository contains sources for **AISB Workspace**, an interface for participants to work through the labs. 

Historically, participants followed instructions to create plain python files with `# %%` cell delimiters and executed them with VS Code Python Interactive window.
The purpose of Workspace is to provide a higher level interface that lets participants abstract more from the code and enable (limited) use of assistant coding agents during exercises
while retaining the option to complete all exercises entirely manually and surface all technical details when needed.

## Lab files
- The bootcamp content is structured into labs: series of exercises that participants complete in pairs. Most exercises are coding exercises but can also be conceptual or something in between.
- Instructions for each lab are provided as one Python `*_workspace.py` file in format documented in [FILE-FORMAT.md](./docs/FILE-FORMAT.md).
- The content lives in [aisb](https://github.com/AI-Security-Bootcamp/aisb) repository. The single source of truth are `*_solution.py` files located there.
  The build system generates other files from them including the `*_workspace.py` files (see also [Writing *_solution.py files](https://github.com/AI-Security-Bootcamp/aisb/blob/main/CLAUDE.md#writing-_solutionpy-files)).

- CI checks that the course's current labs can be read and saved without changes (`aisb_utils/check_labs.py` in `aisb`), and the course's CI runs the same check with Workspace's `main`. A change to the format that existing labs do not fit has to keep reading them.
- Participants never work in the handed-out `*_workspace.py` file: opening it opens their copy, `*_answers.py`.

**Important note:** Any code relevant for AISB Workspace, including the `*_workspace.py` files and the build that generates them, lives in the `aisb-workspace` branch of `AI-Security-Bootcamp/aisb` for now, not on `main`. Changes there must be backwards compatible: the `*_instructions.md` files must stay usable without AISB Workspace.

## Guiding principles
When designing a non-trivial feature, follow these principles.

- Participants are still able to complete everything entirely manually but the assistant agent can do whatever a participant can do.
- When a participant needs help, the primary response is to explain what they need to understand rather than do everything for them; explaining how to fix something can follow, and fixing it autonomously is the last resort (but still allowed).
    - When something is broken, the interface and agent make it easy to understand the situation but don't fix it automatically.
    - Short and to the point responses from the assistant are preferred to avoid flooding participants with lots of text to read. They can (and should be encouraged to) ask own follow up questions instead.
    - Participants can go beyond the default scope of the exercises; in these cases, the agent can be maximally helpful and implement requests autonomously. It should still aim to explain what is relevant for the learning experience.
- The interface is transparent about what is happening - what is being executed, outputs, what the agent does, etc. The participant can also easily see details of what they depend on, e.g., how utilities or tests are implemented.
- From user's perspective, aim for simplicity and clarity, minimise clutter and distractions. Interface needs to be intuitive, not require a lot of explanation up front. Aim for an interface that works well for both a less technical person with no exposure to Jupyter notebooks and for technical experts.
- From implementation perspective, maintainability is important, but you can be ambitious and don't need to shy away from bigger code or design changes if it helps user experience.
- Before designing a non-trivial feature, think about reference solutions you can consider first (e.g., how Google Colab, VS Code, or popular web education platforms work).

## Developing

Python 3.11+, managed with [uv](https://docs.astral.sh/uv/). `uv sync` installs everything.

| Path | Contents |
|---|---|
| `src/aisb_workspace/labfile/` | The lab file format: text to cells and back, form fields, reference solutions. Pure functions, no I/O. |
| `src/aisb_workspace/core/` | The live lab. `answers.py` makes the file participants work in from a handed-out lab; `lab_updates.py` notices when that lab was updated since. `session.py` is the single path for every change to the notebook, by participant or assistant; `reload.py` merges in changes other programs make to the lab file; `terminal.py` is the participant's tmux session; `ports.py` finds the servers it starts, for the browser to open; `views.py` keeps the pages the assistant made for the lab, and `servers.py` runs the servers some of them need, in a tmux session of their own; `telemetry.py` records events for the instructors (docs/TELEMETRY.md); `runner.py` decides whose turn it is on the kernel and follows each run to its end. Around them sit the kernel, outputs, the widget relay (`widgets.py`), editor help answered by the kernel or, when it cannot, from the code (`editor_help.py`, `static_help.py`), undo history, linting and file access. |
| `src/aisb_workspace/server/` | The web server: who may connect (`access.py`), relaying forwarded ports (`proxy.py`), serving each of the assistant's pages as a site of its own (`view_sites.py`), the operations a browser can request (`operations.py`), the open lab and the labs it can switch to (`workspace.py`), and the app that serves pages and the WebSocket (`app.py`). |
| `src/aisb_workspace/assistant/` | The built-in assistant: its instructions (`prompt.py`), the notebook tools it works through (`tools.py`), what it is told to merge a lab update (`merge_update.py`), the chat transcript (`transcript.py`), the models on offer (`models.py`) and the Claude Agent SDK conversation (`agent.py`), whose tool calls Claude Code's auto mode approves or denies. |
| `src/aisb_workspace/cli.py` | The `aisb-workspace` command: start a Workspace in the background (`background.py`) or say where it runs, `list`, `stop`, and `--foreground`, the server itself. Instances (the checkout and a name) are `core/instance.py`; their remembered ports and the identity check, `core/registry.py`. |
| `src/aisb_workspace/config.py` | The user's settings file, `~/.config/aisb-workspace/config.toml`. Update the README's Settings table with any change to its settings. |
| `ui/` | The interface in the browser: Vite, React and TypeScript. `src/protocol.ts` mirrors `docs/PROTOCOL.md`; `connection.ts` is the WebSocket; `store.ts` holds the tab's state and the pure function that applies each event to it; `workspace.ts` joins the two and is what components call. Components sit in folders by what they draw (`cells/`, `forms/`, `outputs/`, `files/`, `outline/`, `markdown/`, `editor/`, `assistant/` for the chat panel, its activity trail and the questions offered next to cells, `review/` for keeping or reverting the assistant's edits, `views/` for the pages it made, `widgets/` for ipywidgets: the comm layer over the WebSocket and the widget manager, which loads with the first widget). Outputs are drawn by JupyterLab's own renderers (`outputs/jupyter.ts`). |
| `src/aisb_workspace/server/static/` | The built interface, which the server serves. Build output: not in git, shipped in the wheel. |
| `scripts/build.sh` | Builds the interface and then a wheel that contains it, for installing on participants' machines. |
| `examples/` | `demo_workspace.py`, a small offline lab that uses every kind of cell and output; use it to try a change to the interface (your answers go to `demo_answers.py`, which git ignores). |
| `docs/PROTOCOL.md` | The messages between browser and server. Update it with any change to operations or events. |
| `docs/FILE-FORMAT.md` | Specification of the lab file format. Update it with any change to `labfile/`. |
| `tests/unit/` | Unit tests. They use the scripted kernel in `fakes.py`, a fake clock and zero delays, so none waits for real time. |
| `tests/integration/` | Tests that start a real kernel or run the real linter. |

Run a lab with `uv run aisb-workspace --foreground path/to/section2_workspace.py` and open the link it prints; without `--foreground` it starts in the background (stop it with `uv run aisb-workspace stop`).
A source checkout has no interface until it is built: `cd ui && npm install && npm run build` (Node 22).

Checks, each run from the repository root:

```bash
uv run pytest tests/unit/test_forms.py   # one file while iterating
uv run pytest tests/integration -n 4     # the tests that start real processes
uv run pytest -n 8                       # everything, in parallel
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

The interface has its own checks, each run from `ui/`:

```bash
npm test          # unit tests (Vitest) of the logic that needs no browser
npm run lint      # ESLint, and Prettier's formatting check (`npm run format` applies it)
npm run build     # type-check, then build into src/aisb_workspace/server/static/
```

CI (`.github/workflows/ci.yml`) runs all of these on every pull request and every push to `main`:
the tests on Python 3.11 and 3.13 (with tmux, for the terminal's tests), and a wheel build that
must contain the interface. A check that passes locally but fails there usually needs tmux, or a
file that is ignored by git.

While working on the interface, `npm run dev` serves it with live reload and passes the WebSocket and
lab files on to a Workspace you have started (`AISB_WORKSPACE_PORT`, default 8765). Open the address
Vite prints: the dev server passes its page's WebSocket on as if it came from Workspace's own page
(`ui/vite.config.ts`), so Workspace's access checks accept it. Pages the assistant made do not open
there, only from the built interface.
Check a change in a real browser against `examples/demo_workspace.py` before calling it done.
The assistant in a Workspace started this way is the real one and costs a few cents per turn;
`--no-assistant` starts without it, and the interface must then show no trace of one.

The assistant is Claude Code, run through the Claude Agent SDK with this machine's Claude credentials. `tests/integration/test_assistant_live.py` exercises it with a real model; it costs money, so it runs only with `AISB_WORKSPACE_LIVE_ASSISTANT=1`. Run it after changing the assistant's instructions or tools.


### Execution environment
- Workspace needs to run on Runpod pods, GCP VMs, and Lambda instances, or locally if someone completes the exercise outside the bootcamp.
  Setup scripts for environments are under [instructor_setup](https://github.com/AI-Security-Bootcamp/aisb/tree/aisb-instructor/instructor_setup).
- Participants connect to each environment via SSH.
- Each pair of participants usually has their own pod or VM, but they can also share a host with other pairs.
- Make sure Workspace doesn't allow unauthorised users to access the environments.
  - Assume participants are trusted and no extra effort to isolate them is needed. 
  - Workspace has no login: it listens only on the machine's loopback address, so SSH access to the host is what authorises a user. Keep it that way: never add an option to listen on another address.
  - Pages the assistant makes and servers on forwarded ports are untrusted code. Each is a site of its own, at `view-<name>.localhost` or `<port>.localhost`, and no request to such a name, WebSockets included, may reach Workspace itself.

### Code Conventions

You pride yourself for writing clean and modular code that doesn't accumulate technical debt, considering the wider context when designing changes, and doing the right thing.

The tool in this repo needs to be fit for purpose, easy to use, but not over-engineered.

- Make sure to write clean and maintainable code. Think about clear purpose for APIs and apt names.
- Make sure code is modular to avoid accumulating complexity.
- Consider different options and their pros and cons for non-trivial changes.
- README.md should only contain information relevant to using Workspace, not implementation details.

### Writing tests
- Test each behaviour once, at the cheapest layer that can prove it.
- Unit tests never wait for real time: use a fake clock or injectable time limits, and hold a fake's turn on a file (its `until`) rather than a `busy` of seconds.
- Assert behaviour and error codes rather than exact wording, unless the wording is the point.

### Running checks without waiting
- While you iterate, run only the tests for what you changed: a test file, or `-k` (a bare `uv run pytest` would run every test one at a time, so it's refused).
- Run every check once, before you push the PR, not while you iterate.
- Run long checks (the full suite, mypy, the UI's build and lint) in the background and carry on working. Read the result when you need it, and assume it passes until then.
- After a failure, re-run only what failed, not everything.
- Don't run a check again when nothing it covers has changed, for example a full suite that another agent has just reported green.

### Authoring pull requests
- Write PR descriptions in plain language such that someone who doesn't have context can understand.
- Include 1-2 sentence summary of what changed, then `## Motivation`, `## What changed`, then whatever other context is necessary.
- Use real Markdown line breaks in pull request bodies, preferably via `gh pr create --body-file` or
  `gh pr edit --body-file` for multiline descriptions. Never encode line breaks as literal `\n`, and
  verify the result with `gh pr view --json body --jq .body` after creating or editing a PR.
