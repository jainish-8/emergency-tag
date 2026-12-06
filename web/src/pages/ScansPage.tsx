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
      <div className="bento-card rounded-2xl p-10 text-center text-sm text-slate-400">
        Loading scan history...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="bento-card rounded-2xl p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-lg font-semibold text-white">Send Test Alert</h1>
            <p className="text-xs text-slate-400">
              Verify your emergency contacts receive alerts on their selected channels before
              sticking your QR tag.
            </p>
          </div>
          {profiles.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={selectedProfileId}
                onChange={(e) => setSelectedProfileId(e.target.value)}
                className="rounded-xl border border-white/10 bg-[#090D15] px-3 py-2 text-xs text-white"
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id} className="bg-[#0B0F17]">
                    {p.display_first_name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={testing}
                onClick={handleSendTestAlert}
                className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-red-500 disabled:opacity-60"
              >
                <BellRing className="h-3.5 w-3.5" />
                {testing ? "Sending..." : "Send Test Alert"}
              </button>
            </div>
          )}
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-red-500/35 bg-red-950/50 px-4 py-3 text-sm text-red-200">
            {error}
          </div>
        )}

        {testResult && (
          <div className="mt-4 rounded-xl border border-emerald-500/35 bg-emerald-950/45 p-4 text-sm text-emerald-200">
            <p className="font-semibold">
              Test alert dispatched: {testResult.sent_count} sent, {testResult.failed_count} failed.
            </p>
            <a
              href={new URL(testResult.alert_url).pathname}
              target="_blank"
              rel="noreferrer"
              className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-emerald-300 underline"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Open Family Alert Page ({new URL(testResult.alert_url).pathname})
            </a>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <h2 className="text-base font-semibold text-white">Recent Scan History</h2>
        {scans.length === 0 ? (
          <div className="bento-card rounded-2xl border-dashed p-8 text-center text-xs text-slate-400">
            No scans recorded yet.
          </div>
        ) : (
          scans.map((scan) => (
            <div key={scan.id} className="bento-card space-y-2.5 rounded-2xl p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-white">{scan.tag_label}</span>
                  <span className="text-xs text-slate-400">({scan.profile_name})</span>
                  {scan.is_test && (
                    <span className="rounded-full border border-sky-500/35 bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300">
                      Test
                    </span>
                  )}
                  {scan.is_bot && (
                    <span className="rounded-full border border-white/10 bg-white/[0.05] px-2 py-0.5 text-[11px] text-slate-400">
                      Bot filtered
                    </span>
                  )}
                  {scan.suppressed_reason && (
                    <span className="rounded-full border border-amber-500/35 bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                      Suppressed: {scan.suppressed_reason}
                    </span>
                  )}
                </div>
                <span className="font-mono text-xs text-slate-400">
                  {new Date(scan.scanned_at).toLocaleString()}
                </span>
              </div>

              {scan.acknowledged_at && (
                <div className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Acknowledged at {new Date(scan.acknowledged_at).toLocaleString()}
                </div>
              )}

              {scan.shared_lat !== null && scan.shared_lng !== null && (
                <div>
                  <a
                    href={`https://maps.google.com/?q=${scan.shared_lat.toFixed(4)},${scan.shared_lng.toFixed(4)}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-xs text-sky-300 underline"
                  >
                    <MapPin className="h-3.5 w-3.5" />
                    View shared location
                  </a>
                </div>
              )}

              {scan.alerts.length > 0 && (
                <div className="flex flex-wrap gap-2 pt-1">
                  {scan.alerts.map((a) => (
                    <span
                      key={a.id}
                      className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium ${
                        a.status === "sent"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                          : a.status === "failed"
                            ? "border-red-500/30 bg-red-500/10 text-red-300"
                            : "border-white/10 bg-white/[0.04] text-slate-300"
                      }`}
                    >
                      {a.contact_name} ({a.channel.toUpperCase()}): {a.status}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
