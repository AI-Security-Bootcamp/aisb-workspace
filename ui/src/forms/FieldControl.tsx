import { useId, useState } from "react";
import type { FieldValue, FormField } from "../protocol";
import { AutoGrowTextarea } from "./AutoGrowTextarea";
import { Combobox } from "./Combobox";

interface FieldControlProps {
  field: FormField;
  /** The value to show: the participant's own if the server has not confirmed it yet. */
  value: FieldValue;
  /** `typing`: more keystrokes are likely to follow, so the change can wait for a pause. */
  onChange(value: FieldValue, timing: "typing" | "now"): void;
  /** The participant has left the field: send what is waiting. */
  onCommit(): void;
  /** Ctrl/Cmd+Enter in a field runs the cell. */
  onRun(): void;
}

/** One form field: its label (the variable's name) and the control that suits its type. */
export function FieldControl({ field, value, onChange, onCommit, onRun }: FieldControlProps) {
  const id = useId();
  const runOnModEnter = (event: React.KeyboardEvent) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      onRun();
    }
  };

  let control: React.ReactNode;
  switch (field.type) {
    case "boolean":
      control = (
        <input
          id={id}
          type="checkbox"
          checked={value === true}
          onChange={(event) => onChange(event.target.checked, "now")}
        />
      );
      break;
    case "dropdown":
      control = field.allow_input ? (
        <Combobox
          id={id}
          value={String(value)}
          options={field.options}
          onChange={(text) => onChange(text, "typing")}
          onCommit={onCommit}
        />
      ) : (
        <select
          id={id}
          className="field-input"
          value={String(value)}
          onChange={(event) => onChange(event.target.value, "now")}
        >
          {/* A value typed into the code that is not among the choices is still shown. */}
          {!field.options.includes(String(value)) && <option value={String(value)}>{String(value)}</option>}
          {field.options.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      );
      break;
    case "slider":
      control = <SliderInput id={id} field={field} value={Number(value)} onChange={onChange} onCommit={onCommit} />;
      break;
    case "integer":
    case "number":
      control = (
        <NumberInput
          id={id}
          integer={field.type === "integer"}
          value={Number(value)}
          onChange={onChange}
          onCommit={onCommit}
        />
      );
      break;
    case "text":
      control = (
        <AutoGrowTextarea
          id={id}
          className="field-input"
          rows={4}
          spellCheck={false}
          value={String(value)}
          onChange={(event) => onChange(event.target.value, "typing")}
          onBlur={onCommit}
        />
      );
      break;
    case "string":
      control = (
        <input
          id={id}
          className="field-input"
          type="text"
          spellCheck={false}
          value={String(value)}
          onChange={(event) => onChange(event.target.value, "typing")}
          onBlur={onCommit}
        />
      );
      break;
  }

  return (
    <div className={`field field-${field.type}`} onKeyDown={runOnModEnter}>
      <label htmlFor={id} className="field-label">
        {field.name}
      </label>
      {control}
    </div>
  );
}

interface NumericProps {
  id: string;
  value: number;
  onChange(value: FieldValue, timing: "typing" | "now"): void;
  onCommit(): void;
}

/**
 * A number box. While it has focus it shows exactly what was typed ("1." or ""
 * on the way to "1.5"); only text that is a valid number is passed on.
 */
function NumberInput({ id, integer, value, onChange, onCommit }: NumericProps & { integer: boolean }) {
  const [typed, setTyped] = useState<string | null>(null);
  const parsed = typed === null ? value : Number(typed);
  const valid =
    typed === null || (typed.trim() !== "" && Number.isFinite(parsed) && (!integer || Number.isInteger(parsed)));
  return (
    <>
      <input
        id={id}
        className="field-input numeric"
        type="number"
        step={integer ? 1 : "any"}
        value={typed ?? String(value)}
        aria-invalid={!valid}
        onChange={(event) => {
          const text = event.target.value;
          setTyped(text);
          const number = Number(text);
          if (text.trim() !== "" && Number.isFinite(number) && (!integer || Number.isInteger(number))) {
            onChange(number, "typing");
          }
        }}
        onBlur={() => {
          setTyped(null); // back to the value the code holds
          onCommit();
        }}
      />
      {!valid && <span className="field-problem">{integer ? "Enter a whole number." : "Enter a number."}</span>}
    </>
  );
}

function SliderInput({ id, field, value, onChange, onCommit }: NumericProps & { field: FormField }) {
  return (
    <span className="field-slider-row">
      <input
        id={id}
        type="range"
        min={field.min ?? 0}
        max={field.max ?? 100}
        step={field.step ?? 1}
        value={value}
        // Dragging produces a stream of values: treat it like typing.
        onChange={(event) => onChange(Number(event.target.value), "typing")}
        onPointerUp={onCommit}
        onBlur={onCommit}
      />
      <output htmlFor={id} className="field-slider-value">
        {value}
      </output>
    </span>
  );
}
