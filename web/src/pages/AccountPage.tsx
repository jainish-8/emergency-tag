import { Download, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function AccountPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [exporting, setExporting] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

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
      setMessage("Account export downloaded.");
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
    <div className="mx-auto max-w-2xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-white">Account &amp; Privacy Rights</h1>
        <p className="text-xs text-slate-400">Signed in as {user?.email}</p>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/35 bg-red-950/50 px-4 py-3 text-sm text-red-200">
          {error}
        </div>
      )}
      {message && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/45 px-4 py-3 text-sm text-emerald-200">
          {message}
        </div>
      )}

      <div className="bento-card rounded-2xl p-6">
        <h2 className="text-base font-semibold text-white">Export My Data (DPDP Act)</h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          Download a JSON copy of your profile, decrypted medical details, contacts, tags, consents,
          and scan history.
        </p>
        <button
          type="button"
          disabled={exporting}
          onClick={handleExport}
          className="mt-4 inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-slate-200 disabled:opacity-60"
        >
          <Download className="h-3.5 w-3.5" />
          {exporting ? "Preparing export..." : "Download Data Export (JSON)"}
        </button>
      </div>

      <div className="bento-card rounded-2xl border-red-500/25 p-6">
        <h2 className="text-base font-semibold text-red-300">Delete Account</h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          Immediately disables all QR tags and active sessions, and schedules permanent data
          deletion within 30 days.
        </p>
        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            placeholder='Type "DELETE" to confirm'
            className="flex-1 rounded-xl border border-white/10 bg-[#090D15] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
          />
          <button
            type="button"
            disabled={deleting}
            onClick={handleDeleteAccount}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-red-500 disabled:opacity-60"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {deleting ? "Deleting..." : "Delete Account"}
          </button>
        </div>
      </div>
    </div>
  );
}
