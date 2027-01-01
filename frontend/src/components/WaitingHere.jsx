import React, { useEffect, useState } from "react";
import { Clock } from "lucide-react";
import { myWaiting } from "../lib/offlineQueue";
import { describeEntry } from "../lib/describeEntry";

/** On a list's own page: what was written there without internet and is not in the list yet. */
export default function WaitingHere({ match, note = "They are added when the internet is back." }) {
  const find = () => myWaiting().filter((e) => e.action && match.test(e.action.url));
  const [items, setItems] = useState(find);
  useEffect(() => {
    const look = () => setItems(find());
    look();
    window.addEventListener("stockbook-queue", look);
    return () => window.removeEventListener("stockbook-queue", look);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!items.length) return null;
  return (
    <div className="my-4 rounded-2xl border border-dashed border-[#B7CBC7] bg-[#F5FAF9] p-3 text-sm text-[#1A2E2C]" data-testid="waiting-here">
      <div className="font-medium"><Clock size={14} className="inline mr-1.5 -mt-0.5" />Waiting on this phone ({items.length})</div>
      <p className="text-xs text-[#5B6F6B]">{note}</p>
      <ul className="mt-1.5 space-y-0.5">{items.map((e) => <li key={e.key} className="break-words">{describeEntry(e)}</li>)}</ul>
    </div>
  );
}
