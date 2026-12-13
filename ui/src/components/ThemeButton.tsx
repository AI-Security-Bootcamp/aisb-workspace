import { useEffect, useState } from "react";
import { onThemeChange, setThemeChoice, type ThemeChoice, themeChoice } from "../theme";
import { IconButton } from "../ui/IconButton";

/** What the button shows for each choice, and the choice its click moves to. */
const STEPS: Record<ThemeChoice, { icon: "contrast" | "sun" | "moon"; label: string; next: ThemeChoice }> = {
  system: { icon: "contrast", label: "Theme: as the system's. Click for light", next: "light" },
  light: { icon: "sun", label: "Theme: light. Click for dark", next: "dark" },
  dark: { icon: "moon", label: "Theme: dark. Click to follow the system", next: "system" },
};

/** A small button at the end of the top bar that cycles the theme: as the system's, light, dark. */
export function ThemeButton() {
  const [choice, setChoice] = useState(themeChoice);
  useEffect(() => onThemeChange(() => setChoice(themeChoice())), []);
  const step = STEPS[choice];
  return (
    <IconButton
      icon={step.icon}
      size={15}
      className="icon-button theme-button"
      label={step.label}
      onClick={() => setThemeChoice(step.next)}
    />
  );
}
