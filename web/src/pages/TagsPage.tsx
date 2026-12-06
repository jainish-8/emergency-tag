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
      setError(err instanceof ApiError ? err.detail : "Could not load tags.");
    }
  }

  if (loading) {
    return (
      <div className="surface-card rounded-xl p-10 text-center text-sm text-[#71717a]">
        Loading tags...
      </div>
    );
  }

  if (profiles.length === 0) {
    return (
      <div className="surface-card rounded-xl p-10 text-center">
        <QrCode className="mx-auto mb-3 h-8 w-8 text-[#71717a]" strokeWidth={1.5} />
        <h1 className="text-base font-medium text-[#ededef]">Create a profile first</h1>
        <p className="mx-auto mt-1 max-w-md text-xs text-[#a1a1aa]">
          Create an emergency profile before generating QR stickers.
        </p>
        <Link
          to="/dashboard"
          className="mt-5 inline-flex h-9 items-center rounded-lg bg-[#ededef] px-4 text-xs font-medium text-[#111214] hover:bg-white"
        >
          Go to profile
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
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-[#ededef]">
            Tags &amp; stickers
          </h1>
          <p className="mt-1 text-xs text-[#a1a1aa]">
            Manage active QR tags and export print-ready Helmet Stickers or Wallet Cards
          </p>
        </div>

        {profiles.length > 1 && (
          <div className="flex items-center gap-1 rounded-lg border border-white/[0.08] bg-[#16171a] p-1">
            {profiles.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => handleSelectProfile(p.id)}
                className={`h-7 rounded-md px-3 text-xs font-medium transition-colors duration-150 ${
                  p.id === activeProfile.id
                    ? "bg-[#23252a] text-[#ededef]"
                    : "text-[#a1a1aa] hover:text-[#ededef]"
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
          className="rounded-lg border border-[#e5484d]/35 bg-[#e5484d]/10 px-4 py-3 text-sm text-[#fca5a5]"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="rounded-lg border border-[#4cc38a]/35 bg-[#4cc38a]/10 px-4 py-3 text-sm text-[#86efac]">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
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
