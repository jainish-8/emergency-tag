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
    `inline-flex h-8 items-center gap-2 rounded-lg px-3 text-sm font-medium transition-colors duration-150 ${
      isActive
        ? "bg-[#23252a] text-[#ededef] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
        : "text-[#a1a1aa] hover:bg-white/[0.04] hover:text-[#ededef]"
    }`;

  return (
    <div className="flex min-h-screen flex-col bg-[#111214] text-[#ededef]">
      <header className="sticky top-0 z-30 border-b border-white/[0.08] bg-[#111214]/95 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6">
          <Link to="/dashboard" className="flex items-center gap-2.5 text-[#ededef]">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-[#dc2626] text-white">
              <ShieldAlert className="h-4 w-4" strokeWidth={1.5} />
            </span>
            <span className="text-[15px] font-medium tracking-tight">Emergency QR Card</span>
          </Link>

          <nav className="flex items-center gap-1" aria-label="Primary">
            <NavLink to="/dashboard" className={navClass}>
              <LayoutGrid className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
              <span>Profile</span>
            </NavLink>
            <NavLink to="/tags" className={navClass}>
              <QrCode className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
              <span>Tags &amp; stickers</span>
            </NavLink>
            <NavLink to="/scans" className={navClass}>
              <Activity className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
              <span>Scans &amp; alerts</span>
            </NavLink>
            <NavLink to="/account" className={navClass}>
              <UserCog className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
              <span>Account</span>
            </NavLink>
          </nav>

          <div className="flex items-center gap-3">
            {user?.email && (
              <span className="hidden text-xs text-[#71717a] md:inline">{user.email}</span>
            )}
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex h-8 items-center gap-2 rounded-lg border border-white/[0.08] bg-[#16171a] px-3 text-xs font-medium text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef]"
            >
              <LogOut className="h-4 w-4" strokeWidth={1.5} />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 sm:py-8">
        <Outlet />
      </main>

      <footer className="border-t border-white/[0.06] py-4 text-center text-xs text-[#71717a]">
        Information entered by the owner. Not medical advice. In an emergency, call 112.
      </footer>
    </div>
  );
}
