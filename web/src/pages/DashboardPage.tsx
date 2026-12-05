import { CheckCircle2, Plus, QrCode, ShieldCheck, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError, type ProfileResponse, type TagResponse } from "../api/client";

export function DashboardPage() {
  const navigate = useNavigate();
  const [profiles, setProfiles] = useState<ProfileResponse[]>([]);
  const [tags, setTags] = useState<TagResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [p, t] = await Promise.all([api.listProfiles(), api.listTags()]);
      setProfiles(p);
      setTags(t);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleConfirmCurrent(profileId: string) {
    setVerifyingId(profileId);
    try {
      const updated = await api.verifyProfile(profileId);
      setProfiles((prev) => prev.map((p) => (p.id === profileId ? updated : p)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not verify profile.");
    } finally {
      setVerifyingId(null);
    }
  }

  if (loading) {
    return <p className="py-12 text-center text-sm text-slate-500">Loading your profiles...</p>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Your Emergency Profiles</h1>
          <p className="text-sm text-slate-600">
            Manage medical details, privacy toggles, emergency contacts, and QR stickers.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate("/profiles/new")}
          className="inline-flex items-center gap-2 rounded-lg bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700"
        >
          <Plus className="h-4 w-4" />
          New Profile
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {profiles.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Users className="mx-auto mb-3 h-10 w-10 text-slate-400" />
          <h2 className="text-lg font-semibold text-slate-900">No emergency profiles yet</h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-slate-600">
            Create a profile for yourself or a family member, add emergency contacts, and download
            a print-ready QR sticker in under 5 minutes.
          </p>
          <button
            type="button"
            onClick={() => navigate("/profiles/new")}
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-slate-800"
          >
            <Plus className="h-4 w-4" />
            Create First Profile
          </button>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {profiles.map((profile) => {
            const profileTags = tags.filter((t) => t.profile_id === profile.id);
            const activeTags = profileTags.filter((t) => t.status === "active");
            const verifiedDate = new Date(profile.last_verified_at).toLocaleDateString();

            return (
              <div
                key={profile.id}
                className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-bold text-slate-900">
                        {profile.display_first_name}
                      </h2>
                      <p className="text-xs text-slate-500">
                        Age: {profile.age_band} · Language: {profile.language.toUpperCase()} · Alert:{" "}
                        {profile.alert_mode}
                      </p>
                    </div>
                    <span className="rounded-lg border border-red-200 bg-red-50 px-2.5 py-1 text-sm font-bold text-red-700">
                      {profile.blood_group === "unknown" ? "Blood N/A" : profile.blood_group}
                    </span>
                  </div>

                  <div className="mt-4 flex flex-wrap gap-2 text-xs">
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                      <QrCode className="h-3.5 w-3.5" />
                      {activeTags.length} active tag(s)
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-700">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      Verified {verifiedDate}
                    </span>
                  </div>
                </div>

                <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
                  <Link
                    to={`/profiles/${profile.id}`}
                    className="rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                  >
                    Manage Profile, Contacts & QR
                  </Link>
                  <button
                    type="button"
                    disabled={verifyingId === profile.id}
                    onClick={() => handleConfirmCurrent(profile.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                    {verifyingId === profile.id ? "Confirming..." : "Confirm Info Current"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
