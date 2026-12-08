import React, { useEffect } from "react";
import { NavLink, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { LogOut, LayoutDashboard, PillBottle, Settings, Menu, History, ScrollText, X, Undo2, ClipboardList, Users, FileText, CalendarClock, BarChart3 } from "lucide-react";
import { useState } from "react";
import InstallAppButton from "./InstallAppButton";
import AdminAlerts from "./AdminAlerts";
import UpdateAppButton from "./UpdateAppButton";
import ThemeSwitch from "./ThemeSwitch";
import { useShortcuts } from "../lib/shortcuts";
import { goBackOneStep } from "../lib/back";
import Logo, { LogoMark } from "./Logo";
import FestivalBanner from "./FestivalBanner";
import { scheduleMorning } from "../lib/morning";
import { useDaily } from "../lib/daily";

const adminNav = [
  { to: "/admin", label: "Today's Board", icon: LayoutDashboard, testid: "nav-admin-home" },
  { to: "/returns", label: "Item Return List", icon: Undo2, testid: "nav-returns" },
  { to: "/admin/medicines", label: "Medicine Database", icon: PillBottle, testid: "nav-medicines" },
  { to: "/customers", label: "Customer Orders", icon: Users, testid: "nav-customers" },
  { to: "/admin/expiry", label: "Expiring Medicines", icon: CalendarClock, testid: "nav-expiry" },
  { to: "/admin/reports", label: "Shop Reports", icon: BarChart3, testid: "nav-reports" },
  { to: "/h1", label: "H1 Register", icon: FileText, testid: "nav-h1" },
  { to: "/admin/history", label: "History & Reports", icon: History, testid: "nav-history" },
  { to: "/admin/activity", label: "Activity & Trash", icon: ScrollText, testid: "nav-activity" },
  { to: "/admin/settings", label: "Settings", icon: Settings, testid: "nav-settings" },
];

const employeeNav = [
  { to: "/employee", label: "Note medicines", icon: ClipboardList, testid: "nav-employee-home" },
  { to: "/returns", label: "Item Return List", icon: Undo2, testid: "nav-returns" },
  { to: "/customers", label: "Customer Orders", icon: Users, testid: "nav-customers" },
  { to: "/h1", label: "H1 Register", icon: FileText, testid: "nav-h1" },
];

export default function AppShell({ children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => { setOpen(false); }, [location.pathname]);
  const daily = useDaily();
  useEffect(() => { scheduleMorning(); }, [daily]); // morning shloka on the phone (again when the festival list changes)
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
    await logout();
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
          {!isAdmin && (
            <div className="mt-4 pt-4 border-t border-[#D9E6E3]">
              <UpdateAppButton />
            </div>
          )}
        </aside>
      )}

      {/* Main */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="border-b border-[#D9E6E3] bg-[#F5FAF9]/95 backdrop-blur-md sticky top-0 z-30 print:hidden">
          <div className="flex items-center justify-between gap-2 px-3 sm:px-4 md:px-10 py-3 md:py-4">
            <div className="flex items-center gap-3">
              {(
                <button
                  data-testid="menu-toggle"
                  onClick={() => setOpen((v) => !v)}
                  aria-label="Menu"
                  className="md:hidden p-2.5 rounded-full bg-[#EAF3F1] hover:bg-[#D9E6E3]"
                >
                  <Menu size={20} />
                </button>
              )}
              <LogoMark size={36} className="hidden sm:block md:hidden" />
              <div className="min-w-0">
                <div className="text-xs uppercase tracking-[0.2em] text-[#5B6F6B]">
                  {isAdmin ? "Admin" : "Team"}
                </div>
                <div className="font-serif text-xl md:text-2xl text-[#1A2E2C] truncate">Welcome, {user?.name}</div>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
            <ThemeSwitch />
            <InstallAppButton />
            <button
              data-testid="logout-btn"
              onClick={handleLogout}
              className="pill-btn inline-flex items-center gap-2 px-3 sm:px-5 py-2 border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1]"
            >
              <LogOut size={16} />
              <span className="text-sm hidden sm:inline">Logout</span>
            </button>
            </div>
          </div>
        </header>
        <main className="flex-1 min-w-0">
          <FestivalBanner className="mx-3 sm:mx-4 md:mx-10 mt-4 max-w-5xl" />
          <div className="page-enter">{children}</div>
        </main>
      </div>
    </div>
  );
}
