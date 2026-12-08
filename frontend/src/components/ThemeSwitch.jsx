import React from "react";
import { Sun, Moon, MonitorSmartphone } from "lucide-react";
import { setThemeChoice, useTheme } from "../lib/theme";

const CHOICES = [
  { id: "light", icon: Sun, label: "Light mode" },
  { id: "dark", icon: Moon, label: "Dark mode" },
  { id: "system", icon: MonitorSmartphone, label: "Auto — same as this phone / computer" },
];

/** Small card with three buttons: light (sun), dark (half moon), auto (phone + screen). */
export default function ThemeSwitch({ className = "" }) {
  const [choice] = useTheme();
  return (
    <div role="radiogroup" aria-label="Light or dark mode" data-testid="theme-switch"
      className={`inline-flex items-center gap-0.5 p-0.5 rounded-full border border-[#D9E6E3] bg-white ${className}`}>
      {CHOICES.map(({ id, icon: Icon, label }) => {
        const on = choice === id;
        return (
          <button key={id} type="button" role="radio" aria-checked={on} title={label} aria-label={label}
            data-testid={`theme-${id}`} onClick={() => setThemeChoice(id)}
            className={`p-1.5 sm:p-2 rounded-full transition-colors ${on ? "bg-[#0F766E] text-white" : "text-[#5B6F6B] hover:bg-[#EAF3F1]"}`}>
            <Icon size={15} strokeWidth={2} />
          </button>
        );
      })}
    </div>
  );
}
