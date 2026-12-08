import { Download, Laptop, LogOut, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError, type SessionResponse } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function AccountPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [sessions, setSessions] = useState<SessionResponse[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [revokingAll, setRevokingAll] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const loadSessions = useCallback(async () => {
    setLoadingSessions(true);
    try {
      const data = await api.listSessions();
      setSessions(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load active sessions.");
    } finally {
      setLoadingSessions(false);
    }
  }, []);

  useEffect(() => {
    void loadSessions();
  }, [loadSessions]);

  async function handleRevokeSession(session: SessionResponse) {
    setError(null);
    setMessage(null);
    setRevokingId(session.id);
    try {
      await api.revokeSession(session.id);
      if (session.is_current) {
        await logout();
        navigate("/login");
        return;
      }
      setSessions((prev) => prev.filter((item) => item.id !== session.id));
      setMessage("Session signed out.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not revoke session.");
    } finally {
      setRevokingId(null);
    }
  }

  async function handleSignOutEverywhere() {
    setError(null);
    setMessage(null);
    setRevokingAll(true);
    try {
      await api.revokeAllSessions();
      await logout();
      navigate("/login");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not sign out everywhere.");
      setRevokingAll(false);
    }
  }

  async function handleExport() {
    setError(null);
    setExporting(true);
    try {
      const data = await api.exportAccount();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `emergency-tag-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setMessage("Account export downloaded");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Export failed.");
    } finally {
      setExporting(false);
    }
  }

  async function handleDeleteAccount() {
    if (confirmText !== "DELETE") {
      setError('Type "DELETE" to confirm permanent account deactivation.');
      return;
    }
    setError(null);
    setDeleting(true);
    try {
      await api.deleteAccount();
      await logout();
      navigate("/login");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete account.");
      setDeleting(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-medium tracking-tight text-[#ededef]">Account &amp; privacy</h1>
        <p className="mt-1 text-xs text-[#a1a1aa]">Signed in as {user?.email}</p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-[#e5484d]/35 bg-[#e5484d]/10 px-4 py-3 text-sm text-[#fca5a5]"
        >
          {error}
        </div>
      )}
      {message && (
        <div className="rounded-lg border border-[#4cc38a]/35 bg-[#4cc38a]/10 px-4 py-3 text-sm text-[#86efac]">
          {message}
        </div>
      )}

      <div className="surface-card rounded-xl p-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 className="text-base font-medium text-[#ededef]">Active sessions</h2>
            <p className="mt-1 text-xs leading-5 text-[#a1a1aa]">
              Review devices signed in to your account and cut off any lost or unrecognized device.
            </p>
          </div>
          <button
            type="button"
            disabled={revokingAll || loadingSessions}
            onClick={handleSignOutEverywhere}
            className="inline-flex h-9 shrink-0 items-center gap-2 rounded-lg border border-white/[0.12] bg-[#16171a] px-3.5 text-xs font-medium text-[#ededef] transition-colors duration-150 hover:border-white/[0.24] hover:bg-[#1f2126] active:scale-[0.98] disabled:opacity-50"
          >
            <LogOut className="h-4 w-4 text-[#a1a1aa]" strokeWidth={1.5} />
            <span>{revokingAll ? "Signing out..." : "Sign out everywhere"}</span>
          </button>
        </div>

        <div className="mt-4 space-y-2.5">
          {loadingSessions ? (
            <p className="text-xs text-[#71717a]">Loading active sessions...</p>
          ) : sessions.length === 0 ? (
            <p className="text-xs text-[#71717a]">No active sessions found.</p>
          ) : (
            sessions.map((session) => (
              <div
                key={session.id}
                className="flex flex-col gap-3 rounded-lg border border-white/[0.08] bg-[#111214]/70 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-start gap-3">
                  <Laptop className="mt-0.5 h-4 w-4 shrink-0 text-[#71717a]" strokeWidth={1.5} />
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-[#ededef]">{session.device}</span>
                      {session.is_current && (
                        <span className="rounded-md border border-[#4cc38a]/35 bg-[#4cc38a]/10 px-2 py-0.5 text-[11px] font-medium text-[#86efac]">
                          This device
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-[#71717a]">
                      {session.rough_location || "Approximate location unavailable"} · Last active{" "}
                      {new Date(session.last_active_at).toLocaleString()}
                    </p>
                  </div>
                </div>

                <button
                  type="button"
                  disabled={revokingId === session.id || revokingAll}
                  onClick={() => handleRevokeSession(session)}
                  className="inline-flex h-8 shrink-0 items-center justify-center rounded-lg border border-white/[0.08] bg-[#16171a] px-3 text-xs font-medium text-[#a1a1aa] transition-colors duration-150 hover:border-[#e5484d]/40 hover:text-[#fca5a5] disabled:opacity-50"
                >
                  {revokingId === session.id ? "Revoking..." : "Revoke"}
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="surface-card rounded-xl p-6">
        <h2 className="text-base font-medium text-[#ededef]">Export data (DPDP Act)</h2>
        <p className="mt-1 text-xs leading-5 text-[#a1a1aa]">
          Download a JSON copy of your profile, decrypted medical details, contacts, tags, consents,
          and scan history.
        </p>
        <button
          type="button"
          disabled={exporting}
          onClick={handleExport}
          className="mt-4 inline-flex h-9 items-center gap-2 rounded-lg bg-[#ededef] px-4 text-xs font-medium text-[#111214] transition-colors duration-150 hover:bg-white active:scale-[0.98] disabled:opacity-50"
        >
          <Download className="h-4 w-4" strokeWidth={1.5} />
          <span>{exporting ? "Preparing export..." : "Download JSON export"}</span>
        </button>
      </div>

      <div className="surface-card rounded-xl border-[#e5484d]/25 p-6">
        <h2 className="text-base font-medium text-[#fca5a5]">Delete account</h2>
        <p className="mt-1 text-xs leading-5 text-[#a1a1aa]">
          Immediately disables all QR tags and active sessions, and schedules permanent deletion
          within 30 days.
        </p>
        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            placeholder='Type "DELETE" to confirm'
            className="input-field h-9 flex-1 rounded-lg px-3 text-sm"
          />
          <button
            type="button"
            disabled={deleting}
            onClick={handleDeleteAccount}
            className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[#dc2626] px-4 text-xs font-medium text-white transition-colors duration-150 hover:bg-[#ef4444] active:scale-[0.98] disabled:opacity-50"
          >
            <Trash2 className="h-4 w-4" strokeWidth={1.5} />
            <span>{deleting ? "Deleting..." : "Delete account"}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
