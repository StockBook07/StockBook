import React, { useState } from "react";
import { Sparkles } from "lucide-react";
import SettingsSection from "./SettingsSection";
import { motionSetting, setMotion, celebrate } from "../lib/motion";

/** Live effects on this phone / computer: soft page entrances, moving festival banner, confetti. */
export default function MotionCard() {
  const [on, setOn] = useState(motionSetting);
  const toggle = () => { const v = !on; setOn(v); setMotion(v); if (v) setTimeout(() => celebrate(), 50); };
  return (
    <SettingsSection id="motion-settings" keywords="animation animations effects motion live moving confetti slow phone battery" title="Animations" icon={Sparkles}
      desc={on ? "On — soft movement and a small celebration when the day's list is ordered." : "Off on this device — everything stays still."}
      right={
        <button type="button" role="switch" aria-checked={on} aria-label="Animations" onClick={toggle} data-testid="motion-switch"
          className={`relative inline-flex h-7 w-12 items-center rounded-full transition-colors ${on ? "bg-[#0F766E]" : "bg-[#B7CBC7]"}`}>
          <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${on ? "translate-x-6" : "translate-x-1"}`} />
        </button>
      }>
      <p className="mt-2 text-sm text-[#5B6F6B]">
        Only for this phone or computer. Turn it off on an old or slow phone. If the phone itself is set to reduce motion, Stockbook stays still too.
      </p>
    </SettingsSection>
  );
}
