import { useEffect, useState } from "react";

// Stockbook Master: the server owner's own app at /master, apart from every shop's login.
// It sends its own key (X-Master-Token) and never a shop login, so the two never mix.
export const MASTER_TOKEN = "master_token";
export const isMasterPage = () => typeof window !== "undefined" && /^\/master(\/|$)/.test(window.location.pathname);

// Is Master's 2-step login on? Big steps (deleting a shop, the backup password) then also ask for a code.
export function useMasterTwoStep(api) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let live = true;
    api.get("/master/security").then((r) => { if (live) setOn(!!r.data?.two_step?.on); }).catch(() => {});
    return () => { live = false; };
  }, [api]);
  return on;
}
