import { Copy, Check, CreditCard, Download, Printer, ShieldAlert } from "lucide-react";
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
      <section className="bento-card rounded-2xl p-5 sm:p-6">
        <h2 className="text-sm font-semibold text-white">Client-Side QR Sticker Generator</h2>
        <p className="mt-2 text-xs text-slate-400">
          Select or create an active QR tag to preview and download print-ready Helmet Stickers
          (3&quot; × 1.2&quot;) or Wallet Emergency Cards (3.375&quot; × 2.125&quot;).
        </p>
      </section>
    );
  }

  if (tag.status === "revoked" || !publicUrl || !svgMarkup) {
    return (
      <section className="bento-card rounded-2xl p-5 sm:p-6">
        <div className="flex items-center gap-2 text-red-300">
          <ShieldAlert className="h-4 w-4" />
          <h2 className="text-sm font-semibold">Sticker Unavailable — Tag Revoked</h2>
        </div>
        <p className="mt-2 text-xs text-slate-400">
          Revoked tags permanently disable their QR token. Click <strong>Regenerate</strong> on this
          tag to issue a new token and print a replacement sticker.
        </p>
      </section>
    );
  }

  return (
    <section className="bento-card rounded-2xl p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-white">Client-Side QR Sticker Studio</h2>
          <p className="text-xs text-slate-400">
            Generated locally in-browser at 600 DPI · QR Level Q (25% scratch recovery)
          </p>
        </div>

        {/* Preset Switcher */}
        <div className="flex items-center gap-1 rounded-xl border border-white/[0.08] bg-[#0B0F17]/80 p-1">
          {(["helmet", "wallet"] as const).map((id) => {
            const active = preset === id;
            const item = STICKER_PRESETS[id];
            return (
              <button
                key={id}
                type="button"
                onClick={() => setPreset(id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  active
                    ? "bg-white text-slate-950 shadow-sm"
                    : "text-slate-400 hover:bg-white/[0.05] hover:text-white"
                }`}
              >
                {id === "wallet" && <CreditCard className="h-3.5 w-3.5" />}
                <span>{item.name}</span>
                <span className="font-mono text-[10px] opacity-75">{item.dimensionsLabel}</span>
              </button>
            );
          })}
        </div>
      </div>

      {tag.status === "paused" && (
        <div className="mb-4 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
          This tag is currently <strong>Paused</strong>. Scans return inactive until you click
          Resume.
        </div>
      )}

      {error && (
        <div className="mb-4 rounded-xl border border-red-500/35 bg-red-950/50 px-3.5 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* Live Preview Canvas */}
      <div className="rounded-xl border border-white/[0.08] bg-[#070A10] p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
          <span>{spec.description}</span>
          <span className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-slate-300">
            {spec.dimensionsLabel} ({spec.exportPngWidth}×{spec.exportPngHeight}px)
          </span>
        </div>

        <div
          className="mx-auto flex items-center justify-center overflow-hidden rounded-xl border border-white/[0.06] bg-[#0B0F17]/60 p-3 sm:p-4 [&_svg]:h-auto [&_svg]:max-w-full [&_svg]:drop-shadow-[0_12px_32px_rgba(0,0,0,0.6)]"
          // Safe: buildStickerSvg escapes all dynamic fields with escapeXml
          dangerouslySetInnerHTML={{ __html: svgMarkup }}
        />

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/[0.07] bg-[#0B0F17] px-3 py-2 text-xs">
          <span className="truncate font-mono text-[11px] text-slate-300">
            {formatShortFallbackUrl(publicUrl)}
          </span>
          <button
            type="button"
            onClick={handleCopyUrl}
            className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-slate-300 transition hover:text-white"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-400" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                Copy URL
              </>
            )}
          </button>
        </div>
      </div>

      {/* Export Controls */}
      <div className="mt-4 flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          disabled={exportingPng}
          onClick={handleDownloadPng}
          className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-red-500 disabled:opacity-60"
        >
          <Download className="h-3.5 w-3.5" />
          {exportingPng ? "Rendering PNG..." : "Download Print PNG (600 DPI)"}
        </button>

        <button
          type="button"
          onClick={handleDownloadSvg}
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/12 bg-white/[0.05] px-4 py-2 text-xs font-semibold text-white transition hover:bg-white/[0.1]"
        >
          <Download className="h-3.5 w-3.5" />
          Download Vector SVG
        </button>

        <button
          type="button"
          onClick={() =>
            printStickerAtExactSize(svgMarkup, preset, `${tag.label} — ${spec.name}`)
          }
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/12 bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/[0.08] hover:text-white"
        >
          <Printer className="h-3.5 w-3.5" />
          Print at Exact Size
        </button>
      </div>
    </section>
  );
}
