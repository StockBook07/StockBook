// Stockbook Master: the server owner's own app at /master, apart from every shop's login.
// It sends its own key (X-Master-Token) and never a shop login, so the two never mix.
export const MASTER_TOKEN = "master_token";
export const isMasterPage = () => typeof window !== "undefined" && /^\/master(\/|$)/.test(window.location.pathname);
