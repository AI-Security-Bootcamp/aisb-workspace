import { useWorkspace } from "../context";
import { Markdown } from "../markdown/Markdown";
import type { Form } from "../protocol";
import { awaitsReview, type CellState, fieldValue } from "../store";
import { FieldControl } from "./FieldControl";

interface FormViewProps {
  cell: CellState;
  form: Form;
  /** The code no longer parses, so the fields cannot be written back into it for now. */
  disabled: boolean;
}

/**
 * A form cell's fields. Changing one rewrites its value in the cell's code (on
 * the server), so the form and the code always agree.
 */
export function FormView({ cell, form, disabled }: FormViewProps) {
  const workspace = useWorkspace();
  return (
    <div className="form">
      {form.description && (
        <Markdown source={form.description} className="form-description" untrusted={awaitsReview(cell)} />
      )}
      {disabled && (
        <p className="form-problem">
          The code of this cell has a syntax error, so the form cannot change it. Show the code to correct it.
        </p>
      )}
      <fieldset className="form-fields" disabled={disabled}>
        {form.fields.map((field) => (
          <FieldControl
            key={field.name}
            field={field}
            value={fieldValue(cell, field.name, field.value)}
            onChange={(value, timing) => workspace.setFormField(cell.id, field.name, value, timing)}
            onCommit={() => workspace.flushEdits()}
            onRun={() => workspace.run([cell.id])}
          />
        ))}
      </fieldset>
    </div>
  );
}
