import React from "react";
import { Toaster } from "sonner";
import "@/App.css";
import ConfirmHost from "@/components/ConfirmDialog";
import VersionWatcher from "@/components/VersionWatcher";
import Master from "@/pages/Master";
import { startMasterLogin } from "@/lib/master";
import { reopenWrongPage } from "@/lib/pages";
import { startApp } from "@/lib/start";
import { useTheme } from "@/lib/theme";

// With this, the server answers with Master's own build number, not the shop app's
const ASK_BUILD = { "X-Master-Token": "none" };

// Stockbook Master, the server owner's own app at /master. Built apart from the shop app
// (scripts/build.js), so nothing about it is in the files a shop downloads.
function MasterApp() {
  const [, mode] = useTheme();
  return (
    <>
      <Toaster position="top-right" richColors theme={mode} />
      <VersionWatcher atOnce headers={ASK_BUILD} />
      <ConfirmHost />
      <Master />
    </>
  );
}

if (!reopenWrongPage(/^\/master(\/|$)/)) {
  startMasterLogin();
  startApp(<MasterApp />);
}
