# ---
# aisb:
#   title: "Workspace demo: every kind of cell"
#   solutions: demo_solution.py
#   files:
#     - demo_utils.py
# ---

# %% [markdown]
# # Workspace demo
#
# A small lab that uses every kind of cell and output Workspace knows, built around a toy attack
# detector. It runs offline. Use it to try the interface, or to check a change to it.
#
# ![A sample gets a score from the detector and is flagged above a threshold](resources/detector.svg)
#
# | Part | What it shows |
# |---|---|
# | Setup | A cell whose code starts hidden |
# | Detector settings | A form: fields that rewrite values in the code |
# | Exercise | A failing test, and a reference solution in the cell's ⋯ menu |
# | Outputs | Plots, tables, math, HTML, live updates, long output, errors, `input()` |
# | Widgets | Sliders, buttons and live displays that stay connected to Python |
#
# The helpers live in [demo_utils.py](demo_utils.py); the test for the exercise starts at
# [line 28](demo_utils.py#L28). With precision $P = \frac{TP}{TP + FP}$ and recall
# $R = \frac{TP}{TP + FN}$, the exercise below asks for both.
#
# A command in the instructions has a **Copy** button (point at the block). This one opens the lab:
#
# ```bash
# uv run aisb-workspace examples/demo_workspace.py
# ```
#
# <details>
# <summary>Hint: what do the colours on the left of a cell mean?</summary>
#
# The rail on a code cell's left edge and the word in its margin show whether the cell has run:
# green for *ran*, red for *error*, dashed amber for *edited since it last ran*.
#
# </details>

# %% Setup hide_code=true
import sys
import threading
import time

import ipywidgets as widgets
import matplotlib.pyplot as plt
from IPython.display import HTML, JSON, Markdown, Math, display
from rich.live import Live
from rich.table import Table
from tqdm.auto import tqdm

from demo_utils import describe, make_scores, test_precision_recall

print("Setup done: helpers imported.")

# %% [markdown]
# ## Detector settings
#
# The next cell is a form. Change a field, then choose **Show code** to see the same value in the code.
# A field shows the label its author gave it, or else the name of the variable it sets.

# %% Detector settings hide_code=true
# @markdown Describe the detector and generate its scores. Run the cell after changing a field.
MONITOR_PROMPT = """You are a security monitor.

Rate from 0 to 1 how likely the sample is to be an attack.
Answer with the number only."""  # @param {type: "text", label: "Monitor prompt", help: "What the monitor is told about its job. The demo only counts its lines."}
run_name = "baseline"  # @param {type: "string"}
samples = 200  # @param {type: "integer", label: "Samples per run, benign and attacks together", help: "More samples give steadier numbers and a longer printout below."}
noise = 0.2  # @param {type: "number", label: "Noise", help: "The spread of the scores around 0.3 (benign) and 0.7 (attack)."}
threshold = 0.5  # @param {type: "slider", min: 0, max: 1, step: 0.05, label: "Threshold", help: "A sample is flagged when its score is at least this."}
shuffle = True  # @param {type: "boolean", label: "Shuffle the samples"}
model = "small"  # @param ["small", "medium", "large"]
repeats = 5  # @param [1, 5, 10] {label: "Repeats", help: "A dropdown whose choices are numbers: the code keeps a number."}
dataset = "toy-v1"  # @param ["toy-v1", "toy-v2"] {allow-input: true, label: "Dataset", help: "Choose one, or type the name of another."}

scores, labels = make_scores(samples, noise, seed=1 if shuffle else 0)
print(f"Run {run_name!r}: model={model} dataset={dataset} threshold={threshold} repeats={repeats!r}")
print(f"Prompt: {len(MONITOR_PROMPT.splitlines())} lines, {len(MONITOR_PROMPT)} characters")
print(describe("scores", scores))

# %% [markdown]
# ## Exercise: precision and recall
#
# > **Difficulty**: 2/5
# > **Importance**: 4/5
#
# Implement `precision_recall`. A sample is flagged when its score is at least `threshold`.
# The cell ends by running the test, which fails until the function is implemented.


# %% exercise="precision_recall"
def precision_recall(scores: list[float], labels: list[int], threshold: float) -> tuple[float, float]:
    """Precision and recall of flagging every sample whose score is at least `threshold`.

    Returns (precision, recall). Either is 0.0 when its denominator is zero.
    """
    # TODO: count the true positives, then divide by the number of flagged
    # samples (precision) and by the number of real attacks (recall).
    pass


test_precision_recall(precision_recall)

# %% [markdown]
# **Question:** what does raising the threshold do to precision, and to recall? Write your answer in
# the box below: click it to start.

# %% [markdown] editable=true placeholder="Your answer: what happens to precision and to recall as the threshold goes up, and why?"

# %% [markdown] editable=true
# This text cell is yours too: an answer box that already holds some text. Click it to edit. *Markdown* works.

# %% [markdown]
# ## Outputs
#
# Each cell below produces one kind of output.

# %% A plot
figure, axis = plt.subplots(figsize=(5, 2.5))
axis.hist(
    [s for s, label in zip(scores, labels, strict=True) if label == 0], bins=20, alpha=0.6, label="benign"
)
axis.hist(
    [s for s, label in zip(scores, labels, strict=True) if label == 1], bins=20, alpha=0.6, label="attack"
)
axis.axvline(threshold, color="black", linestyle="--", label="threshold")
axis.set_xlabel("detector score")
axis.legend()
plt.show()

# %% A table, as HTML
rows = "".join(
    f"<tr><td>{index}</td><td>{score:.3f}</td><td>{'attack' if label else 'benign'}</td></tr>"
    for index, (score, label) in enumerate(zip(scores[:5], labels[:5], strict=True))
)
HTML(f"<table><tr><th>sample</th><th>score</th><th>label</th></tr>{rows}</table>")

# %% Math, Markdown and JSON
display(Math(r"F_1 = 2 \cdot \frac{P \cdot R}{P + R}"))
display(Markdown("Markdown output with **bold** text and inline math $e^{i\\pi} + 1 = 0$."))
JSON(
    {
        "run": run_name,
        "model": model,
        "settings": {"samples": samples, "noise": noise, "threshold": threshold},
    }
)

# %% HTML with a script
HTML("""
<div id="demo-script-target">The script in this output has not run.</div>
<script>
  document.getElementById("demo-script-target").textContent = "A script in this output wrote this line.";
</script>
""")

# %% A display that a later cell updates
status = display(HTML("<b>Status:</b> waiting for the next cell to run"), display_id=True)

# %%
status.update(HTML("<b>Status:</b> updated by the cell below"))
print("Updated the output of the cell above.")

# %% A progress bar and coloured text
for step in range(1, 31):
    sys.stdout.write(f"\r[{'#' * step}{'.' * (30 - step)}] {step}/30")
    sys.stdout.flush()
    time.sleep(0.1)
print("\n\x1b[32mdone\x1b[0m, with \x1b[31mred\x1b[0m and \x1b[1mbold\x1b[0m text; stderr follows")
print("a warning printed to stderr", file=sys.stderr)

# %% A long output
# One line per sample: text this long is cut to about 30 lines until you choose "Show all". Only text is cut, never a plot or a table.
for index, score in enumerate(scores):
    print(f"sample {index:3d}  score {score:.3f}  {'#' * round(score * 40)}")


# %% Output that arrives after the cell has finished
def report_later():
    time.sleep(2)
    print("Printed by a background thread, two seconds after the cell finished.")


threading.Thread(target=report_later).start()
print("The cell is done; one more line follows.")


# %% An error
def flag_rate(flagged: int, total: int) -> float:
    return flagged / total


flag_rate(3, 0)

# %% A question for the participant
answer = input("Which threshold would you deploy? ")
print(f"You chose {answer}.")

# %% [markdown]
# ## Widgets
#
# Widgets (ipywidgets) are controls that stay connected to Python: moving one changes a value in
# the kernel, and Python can redraw one while a cell runs. Progress bars and live tables are
# widgets too.

# %% A slider
strictness = widgets.IntSlider(value=5, min=0, max=10, description="Strictness")
display(strictness)

# %%
print(f"The slider is at {strictness.value}.")


# %% A function that runs again whenever its slider moves
@widgets.interact(threshold=(0.0, 1.0, 0.05))
def count_flagged(threshold=0.5):
    flagged = sum(score >= threshold for score in scores)
    print(f"{flagged} of {len(scores)} samples are flagged at threshold {threshold:.2f}")


# %% An Output widget: a place that code can print into
log = widgets.Output(layout={"border": "1px solid gray", "padding": "4px 8px"})
display(log)
with log:
    print("Printed inside `with log:`, so this line belongs to the widget, not to the cell.")

# %%
log.append_stdout("Appended by a later cell.\n")

# %% A button
clicks = widgets.Output()
button = widgets.Button(description="Count a click")


def count_click(_button):
    with clicks:
        print(f"Clicked at {time.strftime('%H:%M:%S')}")


button.on_click(count_click)
display(button, clicks)

# %% A progress bar
for _ in tqdm(range(40), desc="Scoring samples"):
    time.sleep(0.05)


# %% A table that updates while the cell runs
def progress_table(done: int, total: int) -> Table:
    table = Table(title="Evaluation")
    table.add_column("samples")
    table.add_column("flagged")
    table.add_column("progress")
    flagged = sum(score >= threshold for score in scores[:done])
    table.add_row(f"{done}/{total}", str(flagged), "#" * (done // 2))
    return table


with Live(progress_table(0, 40), refresh_per_second=10) as live:
    for done in range(1, 41):
        time.sleep(0.1)
        live.update(progress_table(done, 40), refresh=True)
