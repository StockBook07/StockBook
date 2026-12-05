import React from "react";
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "sonner";
import { useTheme } from "@/lib/theme";
import VersionWatcher from "@/components/VersionWatcher";
import ConfirmHost from "@/components/ConfirmDialog";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import ProtectedRoute from "@/components/ProtectedRoute";
import Login from "@/pages/Login";
import EmployeeHome from "@/pages/EmployeeHome";
import ReturnsPage from "@/pages/ReturnsPage";
import AdminHome from "@/pages/AdminHome";
import MedicineDatabase from "@/pages/MedicineDatabase";
import Settings from "@/pages/Settings";
import HistoryPage from "@/pages/History";
import ActivityPage from "@/pages/Activity";

function RoleRedirect() {
  const { user, loading } = useAuth();
  if (loading || user === null) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "admin" ? "/admin" : "/employee"} replace />;
}

function App() {
  const [, mode] = useTheme();
  return (
    <AuthProvider>
      <BrowserRouter>
        <Toaster position="top-right" richColors theme={mode} />
        <VersionWatcher />
        <ConfirmHost />
        <Routes>
          <Route path="/" element={<RoleRedirect />} />
          <Route path="/login" element={<Login />} />
          <Route path="/employee" element={<ProtectedRoute><EmployeeHome /></ProtectedRoute>} />
          <Route path="/returns" element={<ProtectedRoute><ReturnsPage /></ProtectedRoute>} />
          <Route path="/admin" element={<ProtectedRoute requireAdmin><AdminHome /></ProtectedRoute>} />
          <Route path="/admin/medicines" element={<ProtectedRoute requireAdmin><MedicineDatabase /></ProtectedRoute>} />
          <Route path="/admin/settings" element={<ProtectedRoute requireAdmin><Settings /></ProtectedRoute>} />
          <Route path="/admin/history" element={<ProtectedRoute requireAdmin><HistoryPage /></ProtectedRoute>} />
          <Route path="/admin/activity" element={<ProtectedRoute requireAdmin><ActivityPage /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
