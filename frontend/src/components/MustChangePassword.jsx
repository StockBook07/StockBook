import React from "react";
import { KeyRound, LogOut } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ChangeMyPassword } from "./StaffPasswordTools";

// A shop owner whose password was set for them chooses their own at the next login. Staff never see this.
// Entries saved on this phone wait meanwhile and are sent once the new password is set.
export default function MustChangePassword() {
  const { user, refresh, logout } = useAuth();
  return (
    <div className="min-h-screen flex items-center justify-center bg-[#F5FAF9] px-4" data-testid="must-change-password">
      <div className="w-full max-w-sm rounded-3xl bg-white border border-[#D9E6E3] p-6 shadow-sm">
        <div className="flex items-center gap-2 text-[#0F766E]"><KeyRound size={20} /><span className="font-semibold">Choose your own password</span></div>
        <p className="mt-2 text-sm text-[#5B6F6B]">
          Hello {user?.name}. Please set a new password that only you know. Type the password you just logged in with first.
        </p>
        <div className="mt-4">
          <ChangeMyPassword onDone={refresh} currentLabel="Password you logged in with" />
        </div>
        <button type="button" onClick={logout} className="mt-4 inline-flex items-center gap-1.5 text-xs text-[#5B6F6B] hover:text-[#1A2E2C]">
          <LogOut size={13} /> Log out
        </button>
      </div>
    </div>
  );
}
