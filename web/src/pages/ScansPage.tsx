import { BellRing, CheckCircle2, ExternalLink, MapPin } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import {
  api,
  ApiError,
  type ProfileResponse,
  type ScanHistoryItem,
  type TestAlertResponse,
} from "../api/client";

export function ScansPage() {
  const [profiles, setProfiles] = useState<ProfileResponse[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [scans, setScans] = useState<ScanHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestAlertResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [p, s] = await Promise.all([api.listProfiles(), api.listScans()]);
      setProfiles(p);
      if (p.length > 0 && !selectedProfileId) {
        setSelectedProfileId(p[0].id);
      }
      setScans(s);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load scan history.");
    } finally {
      setLoading(false);
    }
  }, [selectedProfileId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSendTestAlert() {
    if (!selectedProfileId) return;
    setError(null);
    setTestResult(null);
    setTesting(true);
    try {
      const res = await api.sendTestAlert(selectedProfileId);
      setTestResult(res);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not send test alert.");
    } finally {
      setTesting(false);
    }
  }

  if (loading) {
    return (
      <div className="surface-card rounded-xl p-10 text-center text-sm text-[#71717a]">
        Loading scan history...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-[#ededef]">
            Scans &amp; alerts
          </h1>
          <p className="mt-1 text-xs text-[#a1a1aa]">
            Test contact notifications and inspect recent QR tag scans
          </p>
        </div>

        {profiles.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedProfileId}
              onChange={(e) => setSelectedProfileId(e.target.value)}
              className="input-field h-9 rounded-lg px-3 text-xs"
            >
              {profiles.map((p) => (
                <option key={p.id} value={p.id} className="bg-[#16171a]">
                  {p.display_first_name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={testing}
              onClick={handleSendTestAlert}
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-[#ededef] px-4 text-xs font-medium text-[#111214] transition-colors duration-150 hover:bg-white active:scale-[0.98] disabled:opacity-50"
            >
              <BellRing className="h-4 w-4" strokeWidth={1.5} />
              <span>{testing ? "Sending..." : "Send test alert"}</span>
            </button>
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-[#e5484d]/35 bg-[#e5484d]/10 px-4 py-3 text-sm text-[#fca5a5]"
        >
          {error}
        </div>
      )}

      {testResult && (
        <div className="rounded-lg border border-[#4cc38a]/35 bg-[#4cc38a]/10 p-4 text-sm text-[#86efac]">
          <p className="font-medium tabular-nums">
            Test alert sent: {testResult.sent_count} delivered, {testResult.failed_count} failed
          </p>
          <a
            href={new URL(testResult.alert_url).pathname}
            target="_blank"
            rel="noreferrer"
            className="mt-1.5 inline-flex items-center gap-1.5 text-xs underline"
          >
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.5} />
            <span>Open family alert page</span>
          </a>
        </div>
      )}

      <div className="surface-card rounded-xl p-5 sm:p-6">
        <div className="flex items-center justify-between border-b border-white/[0.08] pb-4">
          <h2 className="text-base font-medium text-[#ededef]">Recent scan events</h2>
          <span className="font-mono text-xs text-[#71717a] tabular-nums">{scans.length}</span>
        </div>

        <div className="divide-y divide-white/[0.06]">
          {scans.length === 0 ? (
            <p className="py-8 text-center text-xs text-[#71717a]">No scans recorded yet</p>
          ) : (
            scans.map((scan) => (
              <div key={scan.id} className="space-y-2 py-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="text-sm font-medium text-[#ededef]">{scan.tag_label}</span>
                    <span className="text-xs text-[#a1a1aa]">{scan.profile_name}</span>
                    {scan.is_test && (
                      <span className="rounded-md border border-white/[0.08] bg-[#1c1d21] px-2 py-0.5 text-xs text-[#a1a1aa]">
                        Test
                      </span>
                    )}
                    {scan.is_bot && (
                      <span className="rounded-md border border-white/[0.08] px-2 py-0.5 text-xs text-[#71717a]">
                        Bot filtered
                      </span>
                    )}
                    {scan.suppressed_reason && (
                      <span className="text-xs text-[#fcd34d]">
                        Suppressed: {scan.suppressed_reason}
                      </span>
                    )}
                  </div>
                  <span className="font-mono text-xs text-[#71717a] tabular-nums">
                    {new Date(scan.scanned_at).toLocaleString()}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-4 text-xs">
                  {scan.acknowledged_at && (
                    <span className="inline-flex items-center gap-1.5 text-[#86efac]">
                      <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                      <span>
                        Acknowledged {new Date(scan.acknowledged_at).toLocaleString()}
                      </span>
                    </span>
                  )}

                  {scan.shared_lat !== null && scan.shared_lng !== null && (
                    <a
                      href={`https://maps.google.com/?q=${scan.shared_lat.toFixed(4)},${scan.shared_lng.toFixed(4)}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 text-[#a1a1aa] underline hover:text-[#ededef]"
                    >
                      <MapPin className="h-3.5 w-3.5" strokeWidth={1.5} />
                      <span>View shared location</span>
                    </a>
                  )}
                </div>

                {scan.alerts.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {scan.alerts.map((a) => {
                      const dot =
                        a.status === "sent"
                          ? "bg-[#4cc38a]"
                          : a.status === "failed"
                            ? "bg-[#e5484d]"
                            : "bg-[#71717a]";
                      return (
                        <span
                          key={a.id}
                          className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#1c1d21] px-2.5 py-1 text-xs text-[#a1a1aa]"
                        >
                          <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
                          <span>
                            {a.contact_name} · {a.channel.toUpperCase()} · {a.status}
                          </span>
                        </span>
                      );
                    })}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
