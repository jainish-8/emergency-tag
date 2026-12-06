import { QrCode } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  api,
  ApiError,
  type ProfileResponse,
  type TagResponse,
} from "../api/client";
import { QrStickerGenerator } from "../components/QrStickerGenerator";
import { TagsManagerCard } from "../components/TagsManagerCard";

export function TagsPage() {
  const [profiles, setProfiles] = useState<ProfileResponse[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState<string>("");
  const [tags, setTags] = useState<TagResponse[]>([]);
  const [selectedTagId, setSelectedTagId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadProfilesAndTags = useCallback(async () => {
    setError(null);
    try {
      const pList = await api.listProfiles();
      setProfiles(pList);
      if (pList.length > 0) {
        const targetId = selectedProfileId || pList[0].id;
        setSelectedProfileId(targetId);
        const tList = await api.listTags(targetId);
        setTags(tList);
        setSelectedTagId((prev) => {
          if (prev && tList.some((t) => t.id === prev)) return prev;
          return tList.find((t) => t.status !== "revoked")?.id ?? tList[0]?.id ?? null;
        });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load tags.");
    } finally {
      setLoading(false);
    }
  }, [selectedProfileId]);

  useEffect(() => {
    void loadProfilesAndTags();
  }, [loadProfilesAndTags]);

  async function handleSelectProfile(profileId: string) {
    setSelectedProfileId(profileId);
    setError(null);
    setNotice(null);
    try {
      const tList = await api.listTags(profileId);
      setTags(tList);
      setSelectedTagId(tList.find((t) => t.status !== "revoked")?.id ?? tList[0]?.id ?? null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load tags for profile.");
    }
  }

  if (loading) {
    return (
      <div className="bento-card rounded-2xl p-10 text-center text-sm text-slate-400">
        Loading Tags &amp; Sticker Studio...
      </div>
    );
  }

  if (profiles.length === 0) {
    return (
      <div className="bento-card rounded-2xl p-10 text-center">
        <QrCode className="mx-auto mb-3 h-10 w-10 text-slate-500" />
        <h1 className="text-lg font-semibold text-white">Create an emergency profile first</h1>
        <p className="mx-auto mt-1 max-w-md text-xs text-slate-400">
          QR stickers link directly to an emergency profile. Create your profile in the Control
          Center first, then generate Helmet Stickers and Wallet Cards.
        </p>
        <Link
          to="/dashboard"
          className="mt-5 inline-flex items-center rounded-xl bg-red-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-red-500"
        >
          Go to Control Center
        </Link>
      </div>
    );
  }

  const activeProfile = profiles.find((p) => p.id === selectedProfileId) ?? profiles[0];
  const activeTag = tags.find((t) => t.id === selectedTagId) ?? tags[0] ?? null;
  const showBloodGroup =
    activeProfile.public_fields.includes("blood_group") &&
    activeProfile.blood_group !== "unknown"
      ? activeProfile.blood_group
      : undefined;

  return (
    <div className="space-y-5">
      <div className="bento-card flex flex-wrap items-center justify-between gap-4 rounded-2xl p-4 sm:px-6">
        <div>
          <h1 className="text-lg font-semibold text-white sm:text-xl">
            Tag Lifecycle &amp; QR Sticker Studio
          </h1>
          <p className="text-xs text-slate-400">
            Manage tag status and rate limits, and export 600 DPI Helmet Stickers &amp; CR80 Wallet
            Cards in-browser.
          </p>
        </div>

        {profiles.length > 1 && (
          <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-white/[0.08] bg-[#0B0F17]/70 p-1">
            {profiles.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => handleSelectProfile(p.id)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  p.id === activeProfile.id
                    ? "bg-white text-slate-950"
                    : "text-slate-400 hover:bg-white/[0.05] hover:text-white"
                }`}
              >
                {p.display_first_name}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-500/35 bg-red-950/50 px-4 py-3 text-sm text-red-200"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/45 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <TagsManagerCard
            profileId={activeProfile.id}
            tags={tags}
            selectedTagId={activeTag?.id ?? null}
            onSelectTag={(t) => setSelectedTagId(t.id)}
            onTagsChange={setTags}
            onError={setError}
            onNotice={setNotice}
          />
        </div>

        <div className="lg:sticky lg:top-20 lg:col-span-6">
          <QrStickerGenerator
            tag={activeTag}
            holderName={
              activeProfile.public_fields.includes("display_name")
                ? activeProfile.display_first_name
                : undefined
            }
            bloodGroup={showBloodGroup}
          />
        </div>
      </div>
    </div>
  );
}
