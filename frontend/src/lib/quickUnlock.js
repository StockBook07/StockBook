// Stockbook Master's phone app: open it, and approve updates, with the phone's fingerprint or face.
// The phone signs the server's question with a key that never leaves it (android QuickUnlock.java,
// backend/master_phone.py). Nothing here exists in a browser or on a computer.
const PHONE_ID = "master_phone_id";
const app = () => window.StockbookAndroid;

export const canQuickUnlock = () => { try { return !!app()?.canQuickUnlock?.(); } catch { return false; } };
export const quickUnlockOn = () => canQuickUnlock() && !!localStorage.getItem(PHONE_ID);

export function forgetQuickUnlock() {
  localStorage.removeItem(PHONE_ID);
  try { app()?.quickUnlockForget?.(); } catch { /* an older app */ }
}

/** Why it didn't work. "password": use the password now; "off": this phone needs a full login again. */
class Stopped extends Error {
  constructor(kind, message) { super(message); this.kind = kind; }
}

let turn = 0;
function ask(method, challenge, title) {
  return new Promise((resolve, reject) => {
    const name = `__quickUnlock${++turn}`;
    window[name] = (json) => {
      delete window[name];
      let r = {};
      try { r = JSON.parse(json) || {}; } catch { /* handled as no answer */ }
      if (r.signature) { resolve(r); return; }
      if (r.error === "gone") {
        forgetQuickUnlock();
        reject(new Stopped("off", "The fingerprints or faces saved on this phone changed. Please log in with your password once."));
      } else if (r.error === "busy") reject(new Stopped("password", "Too many tries. Use your password, or unlock the phone once with its PIN."));
      else if (r.error === "none") reject(new Stopped("password", "This phone has no fingerprint or secure face unlock saved."));
      else reject(new Stopped("password", ""));
    };
    app()[method](name, challenge, title);
  });
}

// The server doesn't know this phone any more (removed, logged out, or a new password)
const refused = (e) => {
  if (e.response?.status !== 403) return e;
  forgetQuickUnlock();
  return new Stopped("off", "This phone needs a full login again.");
};

/** how: {ticket} from a full login just now, or {password, code}. */
export async function turnOnQuickUnlock(api, how) {
  const { data } = await api.post("/master/phone/start", how);
  const { signature, public_key } = await ask("quickUnlockNew", data.challenge, "Turn on fingerprint unlock");
  const r = await api.post("/master/phone/finish", { challenge: data.challenge, signature, public_key });
  localStorage.setItem(PHONE_ID, r.data.phone_id);
}

async function signed(api, path, body, title) {
  let challenge;
  try { challenge = (await api.post(path, { phone_id: localStorage.getItem(PHONE_ID), ...body })).data.challenge; }
  catch (e) { throw refused(e); }
  const { signature } = await ask("quickUnlockSign", challenge, title);
  return { challenge, signature };
}

/** Logs in; the answer is the same as from /master/login. */
export async function quickLogin(api) {
  const proof = await signed(api, "/master/phone/login/start", {}, "Open Stockbook Master");
  try { return (await api.post("/master/phone/login", proof)).data; } catch (e) { throw refused(e); }
}

/** Proof for approving exactly this version. */
export const quickApprove = (api, commit) =>
  signed(api, "/master/phone/approve/start", { commit }, `Approve version ${commit.slice(0, 7)}`);
