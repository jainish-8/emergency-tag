import { Check, Copy, Download, Printer, ShieldAlert } from "lucide-react";
import { useMemo, useState } from "react";

import type { TagResponse } from "../api/client";
import {
  buildStickerSvg,
  downloadSvgAsPng,
  downloadSvgString,
  formatShortFallbackUrl,
  printStickerAtExactSize,
  STICKER_PRESETS,
  type StickerPresetId,
} from "../lib/qrSticker";

interface QrStickerGeneratorProps {
  tag: TagResponse | null;
  holderName?: string;
  bloodGroup?: string;
}

function sanitizeFileSlug(value: string): string {
  return (
    value
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "emergency-tag"
  );
}

export function QrStickerGenerator({
  tag,
  holderName,
  bloodGroup,
}: QrStickerGeneratorProps) {
  const [preset, setPreset] = useState<StickerPresetId>(() =>
    tag?.tag_type === "wallet" ? "wallet" : "helmet"
  );
  const [exportingPng, setExportingPng] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const publicUrl = tag?.public_url ?? null;
  const spec = STICKER_PRESETS[preset];

  const svgMarkup = useMemo(() => {
    if (!tag || !publicUrl) return null;
    return buildStickerSvg({
      preset,
      publicUrl,
      tagLabel: tag.label,
      tagType: tag.tag_type,
      holderName,
      bloodGroup,
    });
  }, [tag, publicUrl, preset, holderName, bloodGroup]);

  async function handleDownloadPng() {
    if (!svgMarkup || !tag) return;
    setError(null);
    setExportingPng(true);
    try {
      const slug = sanitizeFileSlug(tag.label);
      await downloadSvgAsPng(
        svgMarkup,
        spec.exportPngWidth,
        spec.exportPngHeight,
        `${preset}-${slug}.png`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not export PNG.");
    } finally {
      setExportingPng(false);
    }
  }

  function handleDownloadSvg() {
    if (!svgMarkup || !tag) return;
    const slug = sanitizeFileSlug(tag.label);
    downloadSvgString(svgMarkup, `${preset}-${slug}.svg`);
  }

  async function handleCopyUrl() {
    if (!publicUrl) return;
    try {
      await navigator.clipboard.writeText(publicUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API may be unavailable in non-HTTPS contexts
    }
  }

  if (!tag) {
    return (
      <section className="surface-card rounded-xl p-6">
        <h2 className="text-base font-medium text-[#ededef]">Sticker studio</h2>
        <p className="mt-1 text-xs text-[#71717a]">
          Select or create an active tag to export print-ready Helmet Stickers or Wallet Cards
        </p>
      </section>
    );
  }

  if (tag.status === "revoked" || !publicUrl || !svgMarkup) {
    return (
      <section className="surface-card rounded-xl p-6">
        <div className="flex items-center gap-2 text-[#fca5a5]">
          <ShieldAlert className="h-4 w-4" strokeWidth={1.5} />
          <h2 className="text-base font-medium">Tag revoked</h2>
        </div>
        <p className="mt-2 text-xs text-[#a1a1aa]">
          Regenerate this tag to issue a new QR token and print a replacement sticker.
        </p>
      </section>
    );
  }

  return (
    <section className="surface-card rounded-xl p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-medium text-[#ededef]">Sticker studio</h2>
          <p className="mt-0.5 font-mono text-xs text-[#71717a]">
            {spec.dimensionsLabel} · {spec.exportPngWidth}×{spec.exportPngHeight}px
          </p>
        </div>

        <div className="flex items-center gap-1 rounded-lg border border-white/[0.08] bg-[#111214] p-1">
          {(["helmet", "wallet"] as const).map((id) => {
            const active = preset === id;
            const item = STICKER_PRESETS[id];
            return (
              <button
                key={id}
                type="button"
                onClick={() => setPreset(id)}
                className={`h-7 rounded-md px-3 text-xs font-medium transition-colors duration-150 ${
                  active
                    ? "bg-[#23252a] text-[#ededef]"
                    : "text-[#71717a] hover:text-[#ededef]"
                }`}
              >
                {item.name}
              </button>
            );
          })}
        </div>
      </div>

      {tag.status === "paused" && (
        <div className="mb-4 rounded-lg border border-[#f59e0b]/35 bg-[#f59e0b]/10 px-3 py-2 text-xs text-[#fcd34d]">
          Tag is paused. Scans show inactive until resumed.
        </div>
      )}

      {error && (
        <div className="mb-4 rounded-lg border border-[#e5484d]/35 bg-[#e5484d]/10 px-3 py-2 text-xs text-[#fca5a5]">
          {error}
        </div>
      )}

      {/* Physical Sticker Preview — Single Visual Moment */}
      <div className="rounded-xl border border-white/[0.08] bg-[#0b0c0e] p-4 sm:p-5">
        <div
          className="mx-auto flex items-center justify-center overflow-hidden [&_svg]:h-auto [&_svg]:max-w-full"
          // Safe: buildStickerSvg escapes all dynamic fields with escapeXml
          dangerouslySetInnerHTML={{ __html: svgMarkup }}
        />

        <div className="mt-4 flex items-center justify-between gap-3 border-t border-white/[0.06] pt-3 text-xs">
          <span className="truncate font-mono text-[#a1a1aa]">
            {formatShortFallbackUrl(publicUrl)}
          </span>
          <button
            type="button"
            onClick={handleCopyUrl}
            className="inline-flex shrink-0 items-center gap-1.5 text-xs text-[#a1a1aa] transition-colors duration-150 hover:text-[#ededef]"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-[#4cc38a]" strokeWidth={1.5} />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>Copy URL</span>
              </>
            )}
          </button>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={exportingPng}
          onClick={handleDownloadPng}
          className="inline-flex h-9 items-center gap-2 rounded-lg bg-[#ededef] px-4 text-xs font-medium text-[#111214] transition-colors duration-150 hover:bg-white active:scale-[0.98] disabled:opacity-50"
        >
          <Download className="h-4 w-4" strokeWidth={1.5} />
          <span>{exportingPng ? "Rendering..." : "Download PNG"}</span>
        </button>

        <button
          type="button"
          onClick={handleDownloadSvg}
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-white/[0.1] bg-[#1c1d21] px-4 text-xs font-medium text-[#ededef] transition-colors duration-150 hover:bg-[#23252a]"
        >
          <Download className="h-4 w-4 text-[#a1a1aa]" strokeWidth={1.5} />
          <span>Download SVG</span>
        </button>

        <button
          type="button"
          onClick={() =>
            printStickerAtExactSize(svgMarkup, preset, `${tag.label} — ${spec.name}`)
          }
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-white/[0.08] px-3 text-xs font-medium text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef]"
        >
          <Printer className="h-4 w-4" strokeWidth={1.5} />
          <span>Print</span>
        </button>
      </div>
    </section>
  );
}
