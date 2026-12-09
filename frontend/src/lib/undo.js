import { toast } from "sonner";
import { api, formatApiError } from "./api";

/** Success message with an "Undo" button that takes the change back (the server keeps the last few).
 *  token can be one undo token or a list (undone newest first). If opts has its own action,
 *  Undo goes in the second button. */
export function undoToast(message, token, after, opts = {}) {
  const tokens = (Array.isArray(token) ? token : [token]).filter(Boolean);
  if (!tokens.length) { toast.success(message, opts); return; }
  const undo = {
    label: "Undo",
    onClick: async () => {
      try {
        for (const t of [...tokens].reverse()) await api.post(`/undo/${t}`);
        toast("Undone — put back as it was");
      } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
      after?.();
    },
  };
  toast.success(message, { duration: 10000, ...opts, ...(opts.action ? { cancel: undo } : { action: undo }) });
}

/** After a delete: a message with "Undo" (for whoever deleted it, for a few minutes). */
export function quickUndoToast(message, token, after) {
  if (!token) { toast.success(message); return; }
  toast.success(message, {
    duration: 10000,
    action: {
      label: "Undo",
      onClick: async () => {
        try {
          await api.post(`/undo/quick/${token}`);
          toast("Undone — put back as it was");
        } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
        after?.();
      },
    },
  });
}
