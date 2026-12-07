import React from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({ children, requireAdmin = false, allowDesk = false }) {
  const { user, loading } = useAuth();
  if (loading || user === null) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F9F8F6]">
        <div className="text-[#6B726C] font-serif text-2xl">Loading…</div>
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  // The Desk login (shop phone for visiting suppliers) only ever opens the Desk page
  if (user.role === "desk" && !allowDesk) return <Navigate to="/desk" replace />;
  if (allowDesk && user.role === "employee") return <Navigate to="/employee" replace />;
  if (requireAdmin && user.role !== "admin") return <Navigate to="/employee" replace />;
  return children;
}
