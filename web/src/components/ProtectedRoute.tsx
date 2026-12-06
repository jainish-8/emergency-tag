import { ShieldAlert } from "lucide-react";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

function SessionLoadingScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#0B0D10] px-4 text-zinc-400">
      <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-[#12151B] px-4 py-3 text-sm">
        <ShieldAlert className="h-4 w-4 text-red-500" strokeWidth={1.75} />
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
