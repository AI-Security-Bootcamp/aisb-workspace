import { useId } from "react";

interface ComboboxProps {
  id: string;
  value: string;
  options: string[];
  onChange(value: string): void;
  onCommit(): void;
}

/**
 * A text box that also offers a list of suggestions: for dropdown fields that
 * accept typed text. The browser's own datalist keeps it small and accessible.
 */
export function Combobox({ id, value, options, onChange, onCommit }: ComboboxProps) {
  const listId = useId();
  return (
    <>
      <input
        id={id}
        className="field-input"
        type="text"
        list={listId}
        value={value}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onCommit}
      />
      <datalist id={listId}>
        {options.map((option) => (
          <option key={option} value={option} />
        ))}
      </datalist>
    </>
  );
}
