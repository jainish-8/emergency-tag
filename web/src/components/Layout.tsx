import { Activity, LayoutGrid, LogOut, QrCode, ShieldAlert, UserCog } from "lucide-react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate("/login");
  }

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs sm:text-sm font-medium transition ${
      isActive
        ? "border border-white/12 bg-white/[0.08] text-white shadow-sm"
        : "border border-transparent text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
    }`;

  return (
    <div className="relative flex min-h-screen flex-col bg-[#0B0F17] text-slate-100">
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-x-0 top-0 h-80 bg-[radial-gradient(ellipse_at_top,_rgba(220,38,38,0.09),_transparent_65%)]"
      />

      <header className="sticky top-0 z-30 border-b border-white/[0.08] bg-[#0B0F17]/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <Link to="/dashboard" className="flex items-center gap-2.5 font-semibold text-white">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-red-600/90 text-white shadow-sm shadow-red-900/40">
              <ShieldAlert className="h-4.5 w-4.5" strokeWidth={2} />
            </span>
            <div className="leading-tight">
              <span className="block text-sm font-semibold tracking-tight text-white">
                Emergency QR Card
              </span>
              <span className="hidden text-[11px] font-normal text-slate-400 sm:block">
                Owner Control Center
              </span>
            </div>
          </Link>

          <nav className="flex items-center gap-1">
            <NavLink to="/dashboard" className={navClass}>
              <LayoutGrid className="h-3.5 w-3.5" />
              <span>Control Center</span>
            </NavLink>
            <NavLink to="/tags" className={navClass}>
              <QrCode className="h-3.5 w-3.5" />
              <span>Tags &amp; Stickers</span>
            </NavLink>
            <NavLink to="/scans" className={navClass}>
              <Activity className="h-3.5 w-3.5" />
              <span>Scans &amp; Test</span>
            </NavLink>
            <NavLink to="/account" className={navClass}>
              <UserCog className="h-3.5 w-3.5" />
              <span>Account</span>
            </NavLink>
          </nav>

          <div className="flex items-center gap-2.5">
            {user?.email && (
              <span className="hidden rounded-full border border-white/[0.07] bg-white/[0.03] px-2.5 py-1 text-xs text-slate-400 md:inline">
                {user.email}
              </span>
            )}
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.09] bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-white/20 hover:bg-white/[0.07] hover:text-white"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="relative z-10 mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        <Outlet />
      </main>

      <footer className="relative z-10 border-t border-white/[0.06] bg-[#0B0F17]/90 py-4 text-center text-xs text-slate-500">
        Information entered by the owner. Not a medical device or medical advice. In an emergency,
        always call 112.
      </footer>
    </div>
  );
}
