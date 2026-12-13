import { type FormEvent, useState } from "react";
import { useWorkspace } from "../context";
import type { InputRequest } from "../store";

/** The box that answers a running cell's `input()` call. Enter sends the answer. */
export function InputPrompt({ request }: { request: InputRequest }) {
  const workspace = useWorkspace();
  const [value, setValue] = useState("");

  // The box stays until the answer has got through (then the server's word closes it in every tab).
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void workspace.answerInput(value);
  };

  return (
    <form className="input-prompt" onSubmit={submit}>
      <label>
        <span className="input-prompt-text">{request.prompt || "The code is waiting for input:"}</span>
        <input
          className="field-input"
          type={request.password ? "password" : "text"}
          value={value}
          autoFocus
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <button type="submit" className="button">
        Send
      </button>
    </form>
  );
}
