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
