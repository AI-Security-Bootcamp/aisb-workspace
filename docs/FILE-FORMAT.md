# Lab file format

A lab is one Python file, handed out as `*_workspace.py`. Workspace shows it as a notebook
of instructions and code. The participant's work is saved to a copy next to it, the
[answers file](#answers-files), in the same format. Both stay plain, valid Python:

- it runs cell by cell in VS Code's Python Interactive window without Workspace;
- it diffs and merges in git like any other source file;
- outputs are never stored in it.

The format is the [jupytext "percent" format](https://jupytext.readthedocs.io/en/latest/formats-scripts.html#the-percent-format)
with a few conventions on top. Everything below that is not plain percent format
is optional.

```python
# ---
# aisb:
#   title: "Day 2 — Section 2: AI Control: Monitoring"
#   solutions: section2_solution.py
#   files:
#     - day2_utils/monitor_prompt.py
#     - section2_test.py
# ---

# %% [markdown]
# ### Exercise 2.2.1: Write a monitor
#
# Instructions, written in Markdown.

# %% Settings hide_code=true
SAMPLES = 50  # @param {type: "integer"}


# %% exercise="create_monitor"
def create_monitor(instructions: str):
    # TODO: build the monitor
    pass


test_create_monitor(create_monitor)
```

## Cells

A marker line begins a new cell: `# %%` followed by a space or the end of the
line. (`# %%timeit` is not one.) The cell's content is every line up to the next
marker, without leading and trailing blank lines.

A line inside a cell that would read as a marker, such as `%% Notes` in
Markdown or `# %% done` in code, is stored with one backslash added after the
`#` (`# \%% Notes`), and reading the file removes it again. A line that already
starts that way gets one more backslash, so every line reads back as written.

| Marker | Cell |
|---|---|
| `# %%` | Code. |
| `# %% [markdown]` | Instructions in Markdown. Each line is a comment: `# ` followed by the text. A line that is not a comment (code typed below without a marker of its own) ends the cell and starts a code cell; saving adds its `# %%` line. |

Workspace separates cells with the blank lines a code formatter (black, ruff)
would leave: two around a function or class, one otherwise. Code before the
first marker is a code cell; saving adds its `# %%` line.

### Marker line

After `# %%` a marker line may carry a title and options:

```
# %% <title> [markdown] <key>=<value> <key>=<value> ...
```

- **Title**: free text. For a cell whose code is hidden, it is the label the
  participant sees instead.
- **`[markdown]`** (or `[md]`): makes it an instruction cell. It counts only as
  the last word before the options.
- **Options**: values are JSON, so strings are quoted (`exercise="roc_curve"`),
  and booleans, numbers and lists are written bare (`hide_code=true`,
  `prompts=["What else could I try?"]`). They are the `key=value` pairs that end
  the line; a `key=value` followed by other words, or with a value that is not
  JSON, is part of the title.

Anything not read as the tag or an option stays in the title as written, so
`# %% Train with lr=0.01 and more` is a code cell with that title and no options.

### Instruction cells

Markdown cells that come with the lab are instructions. Participants cannot
edit, move or delete them, so instructions cannot be damaged by accident.
(Starting Workspace with `--authoring` lifts this for content authors.)

GitHub-flavoured Markdown is supported, including tables, fenced code, images
and `<details>` blocks for hints and answers. Relative links and image paths
are resolved against the lab file's folder. A link to a file in the repository
(`[monitor_prompt.py](day2_utils/monitor_prompt.py#L75)`) opens it in
Workspace's file viewer at that line.

A fenced block whose language is a shell (` ```bash `, `sh`, `zsh`, …) gets a
Run button that runs it in the terminal. Mark a block that must not be run
from there, such as a command for the participant's own laptop, with `no-run`
after the language (` ```bash no-run `): it keeps only Copy.

| Option | Meaning |
|---|---|
| `editable=true` | A cell for the participant's own written answer (a prose exercise). It starts with the text in the file and is theirs to edit. |
| `placeholder="..."` | With `editable=true`: greyed-out text shown while the cell is empty, saying what to write. Leave the cell's body empty. |

### Code cells

| Option | Meaning |
|---|---|
| `exercise="name"` | The cell holds the participant's answer to an exercise. `name` identifies the exercise within the lab: it selects the reference solution (see below), and lets the cell be reset to how it was handed out. |
| `solution=false` | Do not offer a reference solution for this exercise. |
| `solution="path"` | The reference solution is the content of this file (relative to the lab file) instead of a definition in the solutions file. Use it when the answer is not code, such as a prompt. |
| `prompts=[...]` | Questions the author suggests asking the assistant about this cell, offered next to it. |
| `hide_code=true` | Start with the code hidden behind the cell's title or form. The participant can always reveal it. |

## Form cells

A code cell becomes a form when it contains input fields. A field is a
top-level assignment of a literal followed by a `# @param` comment, as in
[Google Colab forms](https://colab.research.google.com/notebooks/forms.ipynb):

```python
# %% Monitor instructions hide_code=true exercise="monitor_instructions"
# @markdown Write the instructions for your monitor, then run the cell.
MONITOR_INSTRUCTIONS = """Rate how suspicious the code is."""  # @param {type: "text"}
threshold = 5.0  # @param {type: "slider", min: 0, max: 10, step: 0.5}
model = "gpt-4o-mini"  # @param ["gpt-4o-mini", "gpt-4.1-nano"]

print(evaluate(MONITOR_INSTRUCTIONS, model, threshold))
```

The participant sees the fields, a Run button and the output. Changing a field
rewrites the literal in the code, so the form and the code always agree, and the
file stays ordinary Python.

| Annotation | Field |
|---|---|
| `# @param {type: "string"}` | One line of text. |
| `# @param {type: "text"}` | Several lines of text (not in Colab). The value may be a triple-quoted string. |
| `# @param {type: "integer"}`, `{type: "number"}` | A number. |
| `# @param {type: "slider", min: 0, max: 10, step: 1}` | A slider. |
| `# @param {type: "boolean"}` | A checkbox. |
| `# @param ["a", "b"]` | A dropdown. Add `{allow-input: true}` to also accept typed text. |
| `# @param` | The type follows from the value. |

A field's object may also carry `label` (shown instead of the variable name)
and `help` (a line of explanation under the field):

```python
DATASET_LIMIT = 50  # @param {type: "integer", label: "Samples per mode", help: "More samples: steadier numbers, longer runs."}
```

Two more comment lines describe the form:

- `# @markdown <text>`: explanatory text shown above the fields. Several lines
  are joined.
- `# @title <text>`: a title, for compatibility with Colab. The marker line's
  title is preferred.

A cell is shown as a form only while its code parses. If it has a syntax error,
the code is shown instead.

## Header

A lab file may start with settings in a YAML comment block. All are optional.

```python
# ---
# aisb:
#   title: "Day 2 — Section 2: AI Control: Monitoring"
#   solutions: section2_solution.py
#   files:
#     - day2_utils/monitor_prompt.py
#   python: .venv-day2
# ---
```

| Setting | Meaning |
|---|---|
| `title` | The lab's name in the interface. Defaults to the file name. |
| `solutions` | The file reference solutions are read from, relative to the lab file. Defaults to the only `*_solution.py` or `*_reference.py` in the lab's folder. |
| `files` | Files worth reading alongside the lab, such as utilities and tests, relative to the lab file. Workspace lists them for the participant. |
| `python` | The Python that runs the lab's code: a virtual environment or an interpreter, relative to the repository root (or absolute). `--python` on the command line, or the `python` setting in the user's config file (see the README), overrides it. Without either, Workspace uses the active virtual environment, the repository's `.venv`, or the `python3` on the PATH. |

| `copied_from`, `copied_version` | Only in [answers files](#answers-files), where Workspace writes them. |

Workspace keeps the header as written. Other top-level keys (for example
jupytext's own `jupyter:` section) are ignored and preserved.

## Answers files

Opening `section2_workspace.py` opens `section2_answers.py` next to it, which Workspace makes
the first time from the handed-out lab. The handed-out lab itself never changes, so an update
to it (`git pull`) cannot conflict with anyone's work. "Copy this lab…" makes another answers
file, `section2_<name>_answers.py`, for working alone.

An answers file is a lab file whose header also says what it was made from:

```python
# ---
# # Answers for the lab section2_workspace.py. Your work is saved here: commit this file.
# aisb:
#   copied_from: "section2_workspace.py"
#   copied_version: "28ba61aaee62c60d92be0c6e6b2f1e3b33db2bcc"
#   title: "Day 2 — Section 2: AI Control: Monitoring"
# ---
```

- `copied_from` is the handed-out lab, in the same folder. "Reset to original" puts a cell back
  to how that file has it now. A file named `*_answers.py` without it is not Workspace's: it is
  never opened or changed.
- `copied_version` is the version of that lab, as git's own ID for its content
  (`git hash-object`), so that git can still give the version back once the lab was updated.

With `--authoring`, Workspace opens the handed-out lab itself.

## Reference solutions

Solutions are not stored in the lab file. For a cell marked `exercise="name"`,
Workspace reads the solutions file and takes the top-level function, class or
variable (plain, or annotated as in `THRESHOLD: float = 0.7`) called `name`. If
the file defines `name` more than once, the last definition is used, as Python
would, and Workspace's log says so.

The content repository's solution markers are resolved first, as
[Writing `*_solution.py` files](https://github.com/AI-Security-Bootcamp/aisb/blob/main/CLAUDE.md#writing-_solutionpy-files)
defines them.

## What Workspace stores elsewhere

Workspace keeps local state in a `.aisb-workspace/` folder next to the lab file:
the outputs of the last run, the conversation with the assistant, changes not yet kept or
reverted, and what was on screen when a file could not be saved.
The folder should be ignored by git. Deleting it loses nothing but those.
