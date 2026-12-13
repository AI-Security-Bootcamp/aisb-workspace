import type { ButtonHTMLAttributes } from "react";
import { Icon, type IconName } from "./Icon";

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: IconName;
  /** What the button does: its tooltip and its name for screen readers. */
  label: string;
  size?: number;
}

/** A button that shows only an icon. `label` is required so it is never anonymous. */
export function IconButton({ icon, label, size = 15, className = "icon-button", ...rest }: IconButtonProps) {
  return (
    <button type="button" className={className} title={label} aria-label={label} {...rest}>
      <Icon name={icon} size={size} />
    </button>
  );
}
