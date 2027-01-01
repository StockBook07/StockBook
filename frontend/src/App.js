import React, { Suspense, lazy } from "react";
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "sonner";
import { useTheme } from "@/lib/theme";
import VersionWatcher from "@/components/VersionWatcher";
import OfflineSync from "@/components/OfflineSync";
import ChallanWatch from "@/components/ChallanWatch";
import ConfirmHost from "@/components/ConfirmDialog";
import ConflictHost from "@/components/ConflictDialog";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import ProtectedRoute from "@/components/ProtectedRoute";
import Login from "@/pages/Login";
// Each page is its own file, loaded when first needed, so the app opens faster.
// A page whose file is already here is shown at once (no waiting screen in between).
function page(importer) {
  let ready = null; // the page, once its file has loaded
  let loading = null;
  const load = () => {
    if (!loading) {
      loading = importer().then((m) => {
        ready = m.default;
        sessionStorage.removeItem("sb-page-reload");
        return m;
      }, (err) => {
        loading = null;
        // The file is missing (the app was updated while it was open): reload once to get the new files
        if (!sessionStorage.getItem("sb-page-reload")) {
          sessionStorage.setItem("sb-page-reload", "1");
          window.location.reload();
          return new Promise(() => {});
        }
        throw err;
      });
    }
    return loading;
  };
  const Waiting = lazy(load);
  function Page(props) {
    const [Ready] = React.useState(() => ready); // fixed for this visit, so the page is never rebuilt
    return Ready ? <Ready {...props} /> : <Waiting {...props} />;
  }
  Page.load = load;
  return Page;
}

const EmployeeHome = page(() => import("@/pages/EmployeeHome"));
const ReturnsPage = page(() => import("@/pages/ReturnsPage"));
const AdminHome = page(() => import("@/pages/AdminHome"));
const MedicineDatabase = page(() => import("@/pages/MedicineDatabase"));
const PendingChallans = page(() => import("@/pages/PendingChallans"));
const SupplierDatabase = page(() => import("@/pages/SupplierDatabase"));
const Settings = page(() => import("@/pages/Settings"));
const HistoryPage = page(() => import("@/pages/History"));
const ActivityPage = page(() => import("@/pages/Activity"));
const Customers = page(() => import("@/pages/Customers"));
const H1Register = page(() => import("@/pages/H1Register"));
const Expiry = page(() => import("@/pages/Expiry"));
const ShopReports = page(() => import("@/pages/ShopReports"));
const DeskPage = page(() => import("@/pages/DeskPage"));
const FeaturesPage = page(() => import("@/pages/FeaturesPage"));
const PrivacyPage = page(() => import("@/pages/PrivacyPage"));
const CreditBook = page(() => import("@/pages/CreditBook"));
const SupplierLinkPage = page(() => import("@/pages/SupplierLinkPage"));
const HelpPage = page(() => import("@/pages/HelpPage"));

// Start fetching the page being opened right away, while the login is still being checked.
const opening = {
  "/employee": EmployeeHome, "/returns": ReturnsPage, "/admin": AdminHome, "/admin/medicines": MedicineDatabase, "/admin/challans": PendingChallans, "/admin/suppliers": SupplierDatabase,
  "/admin/settings": Settings, "/admin/history": HistoryPage, "/admin/activity": ActivityPage, "/desk": DeskPage, "/features": FeaturesPage, "/privacy": PrivacyPage, "/credit": CreditBook, "/help": HelpPage,
}[window.location.pathname.replace(/\/+$/, "")];
if (opening) opening.load().catch(() => {});

// After the first screen is up, fetch the user's other pages quietly, so they open at once (and offline).
function PreloadPages() {
  const { user } = useAuth();
  const role = user?.role;
  React.useEffect(() => {
    if (!role || role === "desk") return undefined;
    const wanted = role === "admin"
      ? [AdminHome, ReturnsPage, Settings, MedicineDatabase, PendingChallans, SupplierDatabase, HistoryPage, ActivityPage, EmployeeHome]
      : [EmployeeHome, ReturnsPage];
    const t = setTimeout(() => wanted.forEach((p) => p.load().catch(() => {})), 2500);
    return () => clearTimeout(t);
  }, [role]);
  return null;
}

function RoleRedirect() {
  const { user, loading } = useAuth();
  if (loading || user === null) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "admin" ? "/admin" : user.role === "desk" ? "/desk" : "/employee"} replace />;
}

function App() {
  const [, mode] = useTheme();
  return (
    <AuthProvider>
      <BrowserRouter>
        <Toaster position="top-right" richColors theme={mode} />
        <VersionWatcher />
        <OfflineSync />
        <ChallanWatch />
        <ConfirmHost />
        <ConflictHost />
        <PreloadPages />
        <Suspense fallback={null}>
        <Routes>
          <Route path="/" element={<RoleRedirect />} />
          <Route path="/login" element={<Login />} />
          <Route path="/features" element={<FeaturesPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/s/:token" element={<SupplierLinkPage />} />
          <Route path="/credit" element={<ProtectedRoute><CreditBook /></ProtectedRoute>} />
          <Route path="/help" element={<ProtectedRoute><HelpPage /></ProtectedRoute>} />
          <Route path="/desk" element={<ProtectedRoute allowDesk><DeskPage /></ProtectedRoute>} />
          <Route path="/employee" element={<ProtectedRoute><EmployeeHome /></ProtectedRoute>} />
          <Route path="/returns" element={<ProtectedRoute><ReturnsPage /></ProtectedRoute>} />
          <Route path="/admin" element={<ProtectedRoute requireAdmin><AdminHome /></ProtectedRoute>} />
          <Route path="/admin/medicines" element={<ProtectedRoute requireAdmin><MedicineDatabase /></ProtectedRoute>} />
          <Route path="/admin/challans" element={<ProtectedRoute requireAdmin><PendingChallans /></ProtectedRoute>} />
          <Route path="/admin/suppliers" element={<ProtectedRoute requireAdmin><SupplierDatabase /></ProtectedRoute>} />
          <Route path="/admin/settings" element={<ProtectedRoute requireAdmin><Settings /></ProtectedRoute>} />
          <Route path="/admin/history" element={<ProtectedRoute requireAdmin><HistoryPage /></ProtectedRoute>} />
          <Route path="/admin/activity" element={<ProtectedRoute requireAdmin><ActivityPage /></ProtectedRoute>} />
          <Route path="/customers" element={<ProtectedRoute><Customers /></ProtectedRoute>} />
          <Route path="/h1" element={<ProtectedRoute><H1Register /></ProtectedRoute>} />
          <Route path="/admin/expiry" element={<ProtectedRoute requireAdmin><Expiry /></ProtectedRoute>} />
          <Route path="/admin/reports" element={<ProtectedRoute requireAdmin><ShopReports /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
