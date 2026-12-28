import React, { useState } from "react";
import { MessageCircle } from "lucide-react";
import SettingsSection from "./SettingsSection";
import { isComputer, whatsappAppSetting, setWhatsappApp } from "../lib/device";

/** Laptop only: WhatsApp buttons open the installed WhatsApp app instead of a browser tab. */
export default function WhatsAppCard() {
  const [on, setOn] = useState(whatsappAppSetting);
  if (!isComputer()) return null; // phones open the app already
  const toggle = () => { const v = !on; setOn(v); setWhatsappApp(v); };
  return (
    <SettingsSection id="whatsapp-settings" keywords="whatsapp app desktop browser open laptop computer" title="Open WhatsApp in the app" icon={MessageCircle}
      desc={on ? "On — WhatsApp buttons open the WhatsApp app." : "Off — WhatsApp buttons open in the browser."}
      right={
        <button type="button" role="switch" aria-checked={on} aria-label="Open WhatsApp in the app" onClick={toggle} data-testid="whatsapp-app-switch"
          className={`relative inline-flex h-7 w-12 items-center rounded-full transition-colors ${on ? "bg-[#0F766E]" : "bg-[#B7CBC7]"}`}>
          <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${on ? "translate-x-6" : "translate-x-1"}`} />
        </button>
      }>
      <p className="mt-2 text-sm text-[#5B6F6B]">
        Only for this computer. Turn it on if the WhatsApp app is installed here. The first time, the browser asks to open WhatsApp: tick "Always allow", then open it.
        If nothing opens, the app is not installed; turn this off.
      </p>
    </SettingsSection>
  );
}
