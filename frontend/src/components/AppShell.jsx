import React, { useEffect } from "react";
import { NavLink, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import GlobalSearch from "./GlobalSearch";
import { LogOut, LayoutDashboard, PillBottle, Settings, Menu, History, ScrollText, X, Undo2, ClipboardList, Users, FileText, CalendarClock, BarChart3, Plus, LifeBuoy, Wallet, Truck } from "lucide-react";
import { useState } from "react";
import InstallAppButton from "./InstallAppButton";
import OfflineSign from "./OfflineSign";
import AdminAlerts from "./AdminAlerts";
import ChallanBanner from "./ChallanBanner";
import UpdateAppButton from "./UpdateAppButton";
import ThemeSwitch from "./ThemeSwitch";
import LanguageSwitch from "./LanguageSwitch";
import TextSizeSwitch from "./TextSizeSwitch";
import { useShortcuts } from "../lib/shortcuts";
import { goBackOneStep } from "../lib/back";
import Logo, { LogoMark } from "./Logo";
import { clearMorningNotes } from "../lib/morningNotes";
import { useDaily } from "../lib/daily";
import { requestQuickAdd } from "../lib/quickAdd";
import { useKeyboardOpen } from "../lib/keyboard";
import { useOfflineNow } from "../lib/offlineNote";

const adminNav = [
  { to: "/admin", label: "Today's Board", icon: LayoutDashboard, testid: "nav-admin-home" },
  { to: "/returns", label: "Item Return List", icon: Undo2, testid: "nav-returns" },
  { to: "/admin/medicines", label: "Medicine Database", icon: PillBottle, testid: "nav-medicines" },
  { to: "/admin/suppliers", label: "Supplier Database", icon: Truck, testid: "nav-suppliers" },
  { to: "/customers", label: "Customer Orders", icon: Users, testid: "nav-customers" },
  { to: "/credit", label: "Credit Book", icon: Wallet, testid: "nav-credit" },
  { to: "/admin/expiry", label: "Expiring Medicines", icon: CalendarClock, testid: "nav-expiry" },
  { to: "/admin/reports", label: "Shop Reports", icon: BarChart3, testid: "nav-reports" },
  { to: "/h1", label: "H1 Register", icon: FileText, testid: "nav-h1" },
  { to: "/admin/history", label: "History & Reports", icon: History, testid: "nav-history" },
  { to: "/admin/activity", label: "Activity & Trash", icon: ScrollText, testid: "nav-activity" },
  { to: "/admin/settings", label: "Settings", icon: Settings, testid: "nav-settings" },
  { to: "/help", label: "Help", icon: LifeBuoy, testid: "nav-help" },
];

const employeeNav = [
  { to: "/employee", label: "Note medicines", icon: ClipboardList, testid: "nav-employee-home" },
  { to: "/returns", label: "Item Return List", icon: Undo2, testid: "nav-returns" },
  { to: "/customers", label: "Customer Orders", icon: Users, testid: "nav-customers" },
  { to: "/credit", label: "Credit Book", icon: Wallet, testid: "nav-credit" },
  { to: "/h1", label: "H1 Register", icon: FileText, testid: "nav-h1" },
  { to: "/help", label: "Help", icon: LifeBuoy, testid: "nav-help" },
];

export default function AppShell({ children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => { setOpen(false); }, [location.pathname]);
  const daily = useDaily();
  const away = useOfflineNow();
  useEffect(() => { clearMorningNotes(); }, []);
  useShortcuts(location.pathname); // computers: / Ctrl+S Esc, and the cursor starts in the main box
  const home = user?.role === "admin" ? "/admin" : "/employee";
  useEffect(() => { // the phone's Back button (Android app asks this first)
    window.stockbookBack = () => goBackOneStep(navigate, home);
    return () => { delete window.stockbookBack; };
  }, [navigate, home]);
  // Phone menu open: the page behind doesn't scroll, Back/Escape closes it
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = prev; window.removeEventListener("keydown", onKey); };
  }, [open]);

  const handleLogout = async () => {
    if (!(await logout())) return;
    navigate("/login");
  };

  const isAdmin = user?.role === "admin";

  return (
    <div className="min-h-screen bg-[#F5FAF9] text-[#1A2E2C] flex flex-col md:flex-row">
      {isAdmin && <AdminAlerts />}
      {/* Sidebar (admin). On phones it slides in from the left over the page. */}
      {open && (
        <div className="fixed inset-0 z-40 bg-black/30 md:hidden" onClick={() => setOpen(false)} data-testid="menu-backdrop" />
      )}
      {(
        <aside data-testid="side-menu"
          className={`fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] overflow-y-auto bg-[#EAF3F1] shadow-xl transition-transform duration-200 ease-out
            ${open ? "translate-x-0" : "-translate-x-full"}
            md:sticky md:top-0 md:h-screen md:w-64 md:max-w-none md:translate-x-0 md:shadow-none md:bg-[#EAF3F1]/60 md:backdrop-blur-sm
            border-r border-[#D9E6E3] px-6 py-8 print:hidden`}>
          <div className="mb-10 flex items-start justify-between">
            <Logo size={40} />
            <button onClick={() => setOpen(false)} aria-label="Close menu" data-testid="menu-close"
              className="md:hidden p-2 -mr-2 rounded-full text-[#5B6F6B] hover:bg-[#D9E6E3]"><X size={20} /></button>
          </div>
          <nav className="space-y-1">
            {(isAdmin ? adminNav : employeeNav).map((n) => {
              const Icon = n.icon;
              return (
                <NavLink
                  key={n.to}
                  to={n.to}
                  end
                  data-testid={n.testid}
                  onClick={() => setOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-4 py-3 rounded-full transition-colors duration-200 ${
                      isActive
                        ? "bg-gradient-to-r from-[#14998A] to-[#0F766E] text-white shadow-[0_6px_16px_-8px_rgba(15,118,110,0.7)]"
                        : "text-[#1A2E2C] hover:bg-[#D9E6E3]"
                    }`
                  }
                >
                  <Icon size={18} />
                  <span className="text-sm">{n.label}</span>
                </NavLink>
              );
            })}
          </nav>
          <div className="mt-3 pt-3 border-t border-[#D9E6E3]">
            <button type="button" data-testid="logout-btn" onClick={handleLogout}
              className="w-full flex items-center gap-3 px-4 py-3 rounded-full text-[#B04A3A] hover:bg-[#F7E9E4] transition-colors duration-200">
              <LogOut size={18} />
              <span className="text-sm">Log out</span>
            </button>
          </div>
          <div className="mt-3 pt-4 border-t border-[#D9E6E3] space-y-3">
            <div className="flex items-center justify-between gap-2 px-1">
              <span className="text-xs text-[#5B6F6B]">Light / dark</span>
              <ThemeSwitch />
            </div>
            <div className="flex items-center justify-between gap-2 px-1">
              <span className="text-xs text-[#5B6F6B]">Language</span>
              <LanguageSwitch />
            </div>
            <div className="flex items-center justify-between gap-2 px-1">
              <span className="text-xs text-[#5B6F6B]">Text size</span>
              <TextSizeSwitch />
            </div>
            <div className="px-1 text-xs text-[#5B6F6B]" data-testid="menu-user">Signed in as <b className="text-[#1A2E2C]">{user?.name}</b> ({isAdmin ? "Admin" : "Team"})</div>
            {!isAdmin && <UpdateAppButton />}
          </div>
        </aside>
      )}

      {/* Main */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="border-b border-[#D9E6E3] bg-[#F5FAF9]/95 backdrop-blur-md sticky top-0 z-30 print:hidden">
          <div className="flex items-center justify-between gap-2 px-3 sm:px-4 md:px-10 py-3 md:py-4">
            <div className="flex items-center gap-3 min-w-0">
              {(
                <button
                  data-testid="menu-toggle"
                  onClick={() => setOpen((v) => !v)}
                  aria-label="Menu"
                  className="hidden p-2.5 rounded-full bg-[#EAF3F1] hover:bg-[#D9E6E3]"
                >
                  <Menu size={20} />
                </button>
              )}
              <LogoMark size={34} className="md:hidden" />
              <div className="min-w-0" data-testid="header-title">
                <div className="text-[0.6875rem] uppercase tracking-[0.2em] text-[#5B6F6B] truncate">
                  {new Date().toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}
                  <span className="hidden sm:inline"> · {user?.name}</span>
                </div>
                <div className="font-serif text-xl md:text-2xl text-[#1A2E2C] truncate">{daily.shop_name || "Stockbook"}</div>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
            <OfflineSign />
            {user?.role !== "desk" && <GlobalSearch />}
            {/* phones: no room for the sign, the shop's name and this one together, and installing needs the internet */}
            <span className={away.offline || away.waiting ? "hidden sm:contents" : "contents"}><InstallAppButton /></span>
            </div>
          </div>
        </header>
        <main className="flex-1 min-w-0 pb-24 md:pb-0">
          {isAdmin && ["/admin", "/admin/medicines"].includes(location.pathname) && <ChallanBanner />}
          <div className="page-enter">{children}</div>
        </main>
        <BottomTabs isAdmin={isAdmin} home={home} onMore={() => setOpen(true)} menuOpen={open}
          onAdd={() => { if (location.pathname !== home) navigate(home); requestQuickAdd(); }} />
      </div>
    </div>
  );
}

/** Phones: tab bar at the bottom (Board · Returns · + · Customers · More), like the big apps. */
function BottomTabs({ isAdmin, home, onMore, onAdd, menuOpen }) {
  const tabs = [
    { to: home, label: isAdmin ? "Board" : "Note", icon: isAdmin ? LayoutDashboard : ClipboardList, testid: "tab-home" },
    { to: "/returns", label: "Returns", icon: Undo2, testid: "tab-returns" },
    null,
    { to: "/customers", label: "Customers", icon: Users, testid: "tab-customers" },
  ];
  // Phones: while typing, the keyboard pushes the page up; keep the tab bar down behind the keyboard.
  const typing = useKeyboardOpen();
  if (typing) return null;
  return (
    <nav aria-label="Main" data-testid="bottom-tabs"
      className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-[#D9E6E3] bg-[#F5FAF9]/95 backdrop-blur-md print:hidden pb-[env(safe-area-inset-bottom)]">
      <div className="grid grid-cols-5 items-end h-16 max-w-lg mx-auto">
        {tabs.map((t) => t ? (
          <NavLink key={t.to} to={t.to} end data-testid={t.testid}
            className={({ isActive }) => `flex flex-col items-center justify-center gap-0.5 h-full text-[0.6875rem] ${isActive && !menuOpen ? "text-[#0F766E] font-semibold" : "text-[#5B6F6B]"}`}>
            {({ isActive }) => (<>
              <span className={`px-4 py-1 rounded-full transition-colors ${isActive && !menuOpen ? "bg-[#D5EEE9]" : ""}`}><t.icon size={20} /></span>
              {t.label}
            </>)}
          </NavLink>
        ) : (
          <div key="add" className="flex justify-center h-full">
            <button type="button" onClick={onAdd} aria-label="Note an item" data-testid="tab-add"
              className="-mt-5 w-14 h-14 rounded-full bg-gradient-to-br from-[#14998A] to-[#0F766E] text-white shadow-[0_8px_20px_-6px_rgba(15,118,110,0.7)] flex items-center justify-center active:scale-95 transition-transform">
              <Plus size={28} strokeWidth={2.4} />
            </button>
          </div>
        ))}
        <button type="button" onClick={onMore} data-testid="tab-more" aria-label="More"
          className={`flex flex-col items-center justify-center gap-0.5 h-full text-[0.6875rem] ${menuOpen ? "text-[#0F766E] font-semibold" : "text-[#5B6F6B]"}`}>
          <span className={`px-4 py-1 rounded-full ${menuOpen ? "bg-[#D5EEE9]" : ""}`}><Menu size={20} /></span>
          More
        </button>
      </div>
    </nav>
  );
}
