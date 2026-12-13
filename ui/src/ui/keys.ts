// Keyboard shortcuts as the participant's platform writes them.

/** On a Mac, Cmd takes the place Ctrl has elsewhere. */
export const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);

/** The modifier of the usual shortcuts (undo, copy, …): "Cmd" on a Mac, "Ctrl" elsewhere. */
export const MOD_KEY = IS_MAC ? "Cmd" : "Ctrl";

/** A shortcut such as `shortcut("Shift+Z")` for display: "Cmd+Shift+Z" on a Mac, "Ctrl+Shift+Z" elsewhere. */
export function shortcut(keys: string): string {
  return `${MOD_KEY}+${keys}`;
}
