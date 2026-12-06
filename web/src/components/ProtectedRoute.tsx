import { ShieldAlert } from "lucide-react";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

function SessionLoadingScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#111214] px-4 text-[#a1a1aa]">
      <div className="flex items-center gap-2.5 rounded-lg border border-white/[0.08] bg-[#16171a] px-4 py-2.5 text-sm">
        <ShieldAlert className="h-4 w-4 text-[#dc2626]" strokeWidth={1.5} />
        <span>Verifying session</span>
      </div>
    </div>
  );
}

/**
 * Guards authenticated routes by checking the active session from GET /api/auth/me.
 * Unauthenticated visitors are redirected to /login.
 */
export function ProtectedRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return <Outlet />;
}

/**
 * Guards guest-only routes (/login) so signed-in users are routed directly to /dashboard.
 */
export function PublicOnlyRoute() {
  const { user, loading } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (user) {
    return <Navigate to="/dashboard" replace />;
  }

  return <Outlet />;
}
