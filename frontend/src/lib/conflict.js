// Two people change the same record (see backend/conflicts.py). A change goes with the values the person was looking at
// ("seen"). When someone else changed the same thing meanwhile, the server saves nothing and answers with both values;
// the person then chooses, here (online) or in "Entries on this phone" (a change that waited without internet).

/** The values the person sees, to send along with their change. Take them when the form OPENS, not when it is saved. */
export const seenOf = (row, ...fields) => Object.fromEntries(fields.map((f) => [f, row?.[f] ?? null]));

/** The fields both changed ([{ field, label, yours, theirs, now }]), or null when the answer is something else. */
export const conflictOf = (err) => {
  const d = err?.response?.status === 409 ? err.response.data?.detail : null;
  return d?.code === "conflict" && Array.isArray(d.fields) ? d : null;
};

const parsed = (data) => { if (typeof data !== "string") return data || {}; try { return JSON.parse(data); } catch { return {}; } };

/** The change to send after the choice: { data, seen }, or null when nothing of it is left to send. */
export function settled({ method, data, seen }, fields, choice) {
  const body = parsed(data);
  const now = Object.fromEntries(fields.map((f) => [f.field, f.now ?? null]));
  const { _settled, ...before } = seen || {};
  if (choice === "mine") return { data: body, seen: { ...before, ...now, _settled: now } };
  // Theirs: a form's other fields are still saved; a delete, a tick or a move is simply not done
  const form = /^(put|patch)$/i.test(method) && fields.every((f) => f.field in body);
  const more = Object.keys(body).some((k) => !(k in now));
  return form && more ? { data: { ...body, ...now }, seen: { ...before, ...now } } : null;
}

let openBox = null;
export const setConflictBox = (fn) => { openBox = fn; };
/** Ask the person. Without a box on the screen nothing is overwritten: "theirs". */
export const askConflict = (detail) => (openBox ? new Promise((resolve) => openBox({ ...detail, resolve })) : Promise.resolve("theirs"));

export const ASK_ADMIN = "Money is involved, so only an admin can change this now. Your admin can see what you wanted under Activity.";
export const KEPT_THEIRS = "Left as the other person saved it.";
