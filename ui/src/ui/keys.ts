// Keyboard shortcuts as the participant's platform writes them.

/** On a Mac, Cmd takes the place Ctrl has elsewhere. */
export const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);

/** The modifier of the usual shortcuts (undo, copy, …): "Cmd" on a Mac, "Ctrl" elsewhere. */
export const MOD_KEY = IS_MAC ? "Cmd" : "Ctrl";

/** A shortcut such as `shortcut("Shift+Z")` for display: "Cmd+Shift+Z" on a Mac, "Ctrl+Shift+Z" elsewhere. */
export function shortcut(keys: string): string {
  return `${MOD_KEY}+${keys}`;
}

/** Shows or hides the assistant: what VS Code uses for the side bar its chat is in. */
export const ASSISTANT_SHORTCUT = shortcut(IS_MAC ? "Option+B" : "Alt+B");

export function isAssistantShortcut(event: KeyboardEvent): boolean {
  if (!event.altKey || !(IS_MAC ? event.metaKey : event.ctrlKey)) return false;
  // With Option held, a Mac reports the character it would type ("∫"), so go by the key there.
  return event.key.toLowerCase() === "b" || (IS_MAC && event.code === "KeyB");
}
