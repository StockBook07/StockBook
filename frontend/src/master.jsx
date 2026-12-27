import React from "react";
import { Toaster } from "sonner";
import "@/App.css";
import ConfirmHost from "@/components/ConfirmDialog";
import Master from "@/pages/Master";
import { startMasterLogin } from "@/lib/master";
import { startApp } from "@/lib/start";
import { useTheme } from "@/lib/theme";

// Stockbook Master, the server owner's own app at /master. Built apart from the shop app
// (scripts/build.js), so nothing about it is in the files a shop downloads.
function MasterApp() {
  const [, mode] = useTheme();
  return (
    <>
      <Toaster position="top-right" richColors theme={mode} />
      <ConfirmHost />
      <Master />
    </>
  );
}

// Opened from the older version's saved page at another address: drop that saved page and open it fresh
if (!/^\/master(\/|$)/.test(window.location.pathname) && !sessionStorage.getItem("sb-wrong-page")) {
  sessionStorage.setItem("sb-wrong-page", "1");
  const clear = "caches" in window
    ? caches.keys().then((all) => Promise.all(all.filter((k) => /^stockbook-v/.test(k)).map((k) => caches.delete(k)))) : Promise.resolve();
  clear.catch(() => {}).then(() => window.location.reload());
} else {
  startMasterLogin();
  startApp(<MasterApp />);
}
