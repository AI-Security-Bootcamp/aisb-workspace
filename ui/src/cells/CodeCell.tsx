import { useEffect, useMemo, useRef, useState } from "react";
import { useOpenFile, useWorkspace } from "../context";
import { CodeEditor } from "../editor/CodeEditor";
import type { KernelHelp } from "../editor/kernelHelp";
import { FormView } from "../forms/FormView";
import { OutputArea } from "../outputs/OutputArea";
import type { Diagnostic } from "../protocol";
import type { CellState, InputRequest } from "../store";
import { InputPrompt } from "./InputPrompt";
import { RunControl } from "./RunControl";
import { SolutionPanel } from "./SolutionPanel";
import { Suggestions } from "./Suggestions";
import type { RunState } from "./runState";

interface CodeCellProps {
  cell: CellState;
  state: RunState;
  diagnostics?: readonly Diagnostic[];
  /** This cell's `input()` call that is waiting for an answer, if any. */
  input: InputRequest | null;
  /** Move focus into the cell whenever this number changes (and is not 0). */
  focusRequest: number;
  solutionOpen: boolean;
  onCloseSolution(): void;
  onRunAndAdvance(id: string): void;
}

/**
 * A code cell: its code, and below it what running it produced.
 *
 * The code can be out of sight. A form cell shows fields instead, and a cell
 * marked `hide_code` shows a one-line header; either way "Show code" reveals
 * the code, so nothing that runs is ever hidden for good.
 */
export function CodeCell(props: CodeCellProps) {
  const { cell, state } = props;
  const workspace = useWorkspace();
  const openFile = useOpenFile();
  const frame = useRef<HTMLDivElement>(null);

  // While a form's code has a syntax error the server reports no form, and says
  // so (`form_broken`). Keep showing the last one (disabled) rather than have the
  // fields vanish mid-edit. A cell whose fields were removed is no form any more.
  const lastForm = useRef(cell.form);
  if (cell.form !== null || !cell.form_broken) lastForm.current = cell.form;
  const form = cell.form ?? lastForm.current;

  const hasHeader = form !== null || cell.options.hide_code === true;
  const [codeShown, setCodeShown] = useState(cell.options.hide_code !== true);
  const editorVisible = codeShown || !hasHeader;
  const title = cell.title || form?.title || (form ? "" : "Code");

  const kernelHelp = useMemo<KernelHelp>(
    () => ({
      complete: (code, cursor) => workspace.complete(code, cursor, cell.id),
      inspect: (code, cursor) => workspace.inspect(code, cursor, cell.id),
      signature: (code, cursor) => workspace.signature(code, cursor, cell.id),
      viewSource: async (code, cursor) => {
        const kernel = workspace.getState().kernel.status;
        const found = await workspace.locate(code, cursor, cell.id);
        if (found?.path) {
          openFile({ path: found.path, line: found.line ?? null, endLine: null });
          return null;
        }
        // While Python is busy only the code was read, which knows less than the running program.
        if (kernel === "busy") return "No file found from reading the code; try again when the cell has finished.";
        return "Defined in this lab or built into Python: there is no file to show.";
      },
    }),
    [workspace, openFile, cell.id],
  );

  // With the code hidden there is no editor to focus: go to the first control instead.
  useEffect(() => {
    if (props.focusRequest && !editorVisible) {
      frame.current?.querySelector<HTMLElement>("input, textarea, select, .button")?.focus();
    }
    // Only a new request moves focus, not showing or hiding the code.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.focusRequest]);

  return (
    <>
      <div className="code-frame" ref={frame}>
        {hasHeader && (
          <header className="code-header">
            {title && <span className="code-title">{title}</span>}
            {form === null && <RunControl cell={cell} state={state} />}
            {/* On the left with the rest: the cell's toolbar appears over the right end. */}
            <button type="button" className="link" aria-expanded={codeShown} onClick={() => setCodeShown(!codeShown)}>
              {codeShown ? "Hide code" : "Show code"}
            </button>
          </header>
        )}
        {form !== null && (
          <>
            <FormView cell={cell} form={form} disabled={cell.form === null} />
            <div className="form-run">
              <RunControl cell={cell} state={state} prominent />
            </div>
          </>
        )}
        {editorVisible && (
          <CodeEditor
            value={cell.source}
            language="python"
            label="Code cell (Python)"
            diagnostics={props.diagnostics}
            kernelHelp={kernelHelp}
            focusRequest={props.focusRequest}
            onChange={(source) => workspace.editSource(cell.id, source)}
            onRun={(advance) => (advance ? props.onRunAndAdvance(cell.id) : workspace.run([cell.id]))}
          />
        )}
      </div>

      {props.solutionOpen && <SolutionPanel cell={cell} onClose={props.onCloseSolution} />}
      <OutputArea outputs={cell.outputs} running={cell.status === "running"} old={cell.outputs_are_old} />
      {props.input && <InputPrompt request={props.input} />}
      <Suggestions cell={cell} />
    </>
  );
}
