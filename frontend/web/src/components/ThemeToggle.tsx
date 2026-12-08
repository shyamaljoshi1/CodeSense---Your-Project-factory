import { useTheme } from "../state/theme";
import { IconMoon, IconSun } from "./Icons";

/** variant "side": on the dark sidebar · "plain": on light surfaces · "icon": icon-only (mobile top bar) */
export function ThemeToggle({ variant = "plain" }: { variant?: "side" | "plain" | "icon" }) {
  const { theme, toggle } = useTheme();
  const label = theme === "dark" ? "Light mode" : "Dark mode";
  const icon = theme === "dark" ? <IconSun /> : <IconMoon />;
  if (variant === "icon") {
    return <button type="button" className="icon-btn" onClick={toggle} aria-label={label} title={label}>{icon}</button>;
  }
  return (
    <button type="button" className="btn btn-s btn-sm" onClick={toggle}>
      {icon}<span>{label}</span>
    </button>
  );
}
