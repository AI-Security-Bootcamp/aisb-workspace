import sys

from aisb_workspace.core.files import LabFiles, virtual_environment


def lab_in_repository(tmp_path):
    (tmp_path / ".git").mkdir()
    section = tmp_path / "2.2-monitoring"
    section.mkdir()
    lab = section / "day2_workspace.py"
    lab.write_text("")
    return LabFiles(lab)


def fake_environment(folder):
    (folder / "bin").mkdir(parents=True)
    interpreter = folder / "bin" / "python"
    interpreter.write_text("")
    return interpreter


def test_the_repository_root_is_where_dot_git_is(tmp_path):
    files = lab_in_repository(tmp_path)

    assert files.root == tmp_path
    assert files.display_path(files.lab_path) == "2.2-monitoring/day2_workspace.py"


def test_python_prefers_the_command_line_then_the_lab_then_the_active_environment(tmp_path, monkeypatch):
    files = lab_in_repository(tmp_path)
    named = fake_environment(tmp_path / ".venv-day2")
    active = fake_environment(tmp_path / "active")
    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / "active"))

    assert files.python("/custom/python", ".venv-day2") == "/custom/python"
    assert files.python(str(tmp_path / ".venv-day2"), None) == str(named)  # --python may be a folder too
    assert files.python(None, ".venv-day2") == str(named)
    assert files.python(None, ".venv-day2/bin/python") == str(named)  # an interpreter is fine too
    assert files.python(None, None) == str(active)
    assert files.python(None, ".venv-missing") == str(active)


def test_python_falls_back_to_the_one_on_the_path(tmp_path, monkeypatch):
    files = lab_in_repository(tmp_path)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/python3")
    assert files.python(None, None) == "/usr/bin/python3"

    monkeypatch.setattr("shutil.which", lambda name: None)
    assert files.python(None, None) == sys.executable


def test_the_only_solution_file_in_the_folder_is_used_unless_one_is_named(tmp_path):
    files = lab_in_repository(tmp_path)
    (files.folder / "section2_solution.py").write_text("def f():\n    return 1\n")
    assert files.load_solutions(None) == {"f": "def f():\n    return 1"}

    (files.folder / "other_solution.py").write_text("def g(): ...\n")
    assert files.load_solutions(None) == {}  # ambiguous: the lab has to name one
    assert list(files.load_solutions("other_solution.py")) == ["g"]


def test_solutions_are_read_again_only_when_the_file_changes(tmp_path, monkeypatch):
    import os

    from aisb_workspace.core import files as files_module

    files = lab_in_repository(tmp_path)
    solution = files.folder / "section2_solution.py"
    solution.write_text("def f():\n    return 1\n")
    parses = []
    real_read = files_module.solution_definitions
    monkeypatch.setattr(
        files_module, "solution_definitions", lambda text: parses.append(1) or real_read(text)
    )

    files.load_solutions(None)
    files.load_solutions(None)
    assert len(parses) == 1

    solution.write_text("def f():\n    return 2\n")
    os.utime(solution, ns=(1, 1))  # a different modification time, whatever the clock's resolution
    assert files.load_solutions(None) == {"f": "def f():\n    return 2"}
    assert len(parses) == 2


def test_a_name_defined_twice_in_the_solutions_is_reported_and_the_last_is_used(tmp_path, caplog):
    files = lab_in_repository(tmp_path)
    (files.folder / "section2_solution.py").write_text(
        "def loss():\n    return 1\n\ndef loss():\n    return 2\n"
    )

    assert files.load_solutions(None) == {"loss": "def loss():\n    return 2"}
    assert "defines loss more than once" in caplog.text


# ---- the kernel's environment ----


def test_kernels_draw_rich_output_to_fit_the_page_unless_told_otherwise():
    from aisb_workspace.core.kernel import OUTPUT_COLUMNS, output_environment

    assert output_environment({}) == {"JUPYTER_COLUMNS": str(OUTPUT_COLUMNS)}
    assert output_environment({"JUPYTER_COLUMNS": "140"}) == {}, "a width the user set is kept"


def test_the_virtual_environment_of_an_interpreter_is_the_folder_with_pyvenv_cfg(tmp_path):
    interpreter = fake_environment(tmp_path / ".venv-day2")
    assert virtual_environment(str(interpreter)) is None  # no pyvenv.cfg: not a virtual environment
    (tmp_path / ".venv-day2" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    assert virtual_environment(str(interpreter)) == tmp_path / ".venv-day2"
    assert virtual_environment("/usr/bin/python3") is None
