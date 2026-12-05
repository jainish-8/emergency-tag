import { BellRing, CheckCircle2, MapPin } from "lucide-react";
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
    return <p className="py-12 text-center text-sm text-slate-500">Loading scan history...</p>;
  }

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold text-slate-900">Send Test Alert</h1>
            <p className="text-sm text-slate-600">
              Confirm your emergency contacts receive alerts before sticking your QR tag.
            </p>
          </div>
          {profiles.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={selectedProfileId}
                onChange={(e) => setSelectedProfileId(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.display_first_name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={testing}
                onClick={handleSendTestAlert}
                className="inline-flex items-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60"
              >
                <BellRing className="h-4 w-4" />
                {testing ? "Sending..." : "Send Test Alert"}
              </button>
            </div>
          )}
        </div>

        {error && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {testResult && (
          <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
            <p className="font-semibold">
              Test alert dispatched: {testResult.sent_count} sent, {testResult.failed_count} failed.
            </p>
            <a
              href={new URL(testResult.alert_url).pathname}
              target="_blank"
              rel="noreferrer"
              className="mt-1 inline-block font-medium text-emerald-700 underline"
            >
              Open Family Alert Page ({new URL(testResult.alert_url).pathname})
            </a>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <h2 className="text-lg font-bold text-slate-900">Recent Scan History</h2>
        {scans.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
            No scans recorded yet.
          </div>
        ) : (
          scans.map((scan) => (
            <div key={scan.id} className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-bold text-slate-900">{scan.tag_label}</span>
                  <span className="ml-2 text-xs text-slate-500">({scan.profile_name})</span>
                  {scan.is_test && (
                    <span className="ml-2 rounded bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-700">
                      Test
                    </span>
                  )}
                  {scan.is_bot && (
                    <span className="ml-2 rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                      Bot filtered
                    </span>
                  )}
                  {scan.suppressed_reason && (
                    <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
                      Suppressed: {scan.suppressed_reason}
                    </span>
                  )}
                </div>
                <span className="text-xs text-slate-500">
                  {new Date(scan.scanned_at).toLocaleString()}
                </span>
              </div>

              {scan.acknowledged_at && (
                <div className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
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
                    className="inline-flex items-center gap-1 text-xs text-blue-700 underline"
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
                      className={`rounded-lg border px-2.5 py-1 text-xs ${
                        a.status === "sent"
                          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                          : a.status === "failed"
                            ? "border-red-200 bg-red-50 text-red-700"
                            : "border-slate-200 bg-slate-50 text-slate-700"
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
