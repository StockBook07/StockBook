import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/** Pages opened from the one search box get what to show in the address: /returns?find=dolo.
 *  set(value) is called with ?<name>= each time the address changes (also on the same page). */
export function useFindParam(set, name = "find") {
  const { search } = useLocation();
  useEffect(() => {
    const v = new URLSearchParams(search).get(name);
    if (v) set(v);
  }, [search]); // eslint-disable-line react-hooks/exhaustive-deps
}
