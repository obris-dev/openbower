import type { LucideIcon } from "lucide-react";
import type { ButtonHTMLAttributes } from "react";

import { TouchTarget } from "./button-classes";
import { cn } from "./cn";

type IconButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children" | "aria-label" | "title"> & {
  /** The button's accessible name and its tooltip: a glyph alone names
   * nothing. */
  label: string;
  icon: LucideIcon;
};

/** A glyph alone as a button, for a spot beside the text it acts on,
 * where a labelled button would push the text out of its box. A coarse
 * pointer gets the 44px touch target and the keyboard the focus ring,
 * which a hand-rolled one drops. */
export function IconButton({ label, icon: Icon, className, type = "button", ...rest }: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={cn(
        "relative shrink-0 rounded p-1 text-faint transition-colors hover:bg-wash hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-signal-600",
        className,
      )}
      {...rest}
    >
      <TouchTarget>
        <Icon aria-hidden className="h-4 w-4" />
      </TouchTarget>
    </button>
  );
}
