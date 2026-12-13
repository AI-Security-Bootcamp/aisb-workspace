import { Icon } from "../ui/Icon";

interface AssistantButtonProps {
  /** The chat is open beside the notebook. */
  open: boolean;
  /** The assistant is working on a turn. */
  running: boolean;
  onToggle(): void;
}

/** In the top bar: shows or hides the chat. With the chat hidden it still shows that the assistant is at work. */
export function AssistantButton({ open, running, onToggle }: AssistantButtonProps) {
  const working = running && !open;
  return (
    <button
      type="button"
      className={open ? "button assistant active" : "button assistant"}
      title={working ? "The assistant is working. Show the conversation." : "Show or hide the assistant"}
      aria-pressed={open}
      onClick={onToggle}
    >
      {working ? <span className="spinner" aria-hidden="true" /> : <Icon name="sparkle" size={14} />} Assistant
    </button>
  );
}
