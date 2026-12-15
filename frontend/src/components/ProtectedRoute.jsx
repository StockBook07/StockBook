import React from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import MustChangePassword from "./MustChangePassword";

export default function ProtectedRoute({ children, requireAdmin = false, allowDesk = false }) {
  const { user, loading } = useAuth();
  if (loading || user === null) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5FAF9]">
        <div className="text-[#5B6F6B] font-serif text-2xl">Loading…</div>
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  // A temporary password (or "choose your own" from the owner): nothing else opens until they set their own
  if (user.must_change) return <MustChangePassword />;
  // The Desk login (shop phone for visiting suppliers) only ever opens the Desk page
  if (user.role === "desk" && !allowDesk) return <Navigate to="/desk" replace />;
  if (allowDesk && user.role === "employee") return <Navigate to="/employee" replace />;
  if (requireAdmin && user.role !== "admin") return <Navigate to="/employee" replace />;
  return children;
}
