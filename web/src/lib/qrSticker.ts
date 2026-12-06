import QRCode from "qrcode";

export type StickerPresetId = "helmet" | "wallet";

export interface StickerPresetSpec {
  id: StickerPresetId;
  name: string;
  dimensionsLabel: string;
  widthIn: number;
  heightIn: number;
  viewBoxWidth: number;
  viewBoxHeight: number;
  exportPngWidth: number;
  exportPngHeight: number;
  description: string;
}

export const STICKER_PRESETS: Record<StickerPresetId, StickerPresetSpec> = {
  helmet: {
    id: "helmet",
    name: "Helmet Sticker",
    dimensionsLabel: '3" × 1.2"',
    widthIn: 3,
    heightIn: 1.2,
    viewBoxWidth: 900,
    viewBoxHeight: 360,
    exportPngWidth: 1800,
    exportPngHeight: 720,
    description:
      "Matte-black high-contrast emergency badge with QR (Level Q) and short fallback URL.",
  },
  wallet: {
    id: "wallet",
    name: "Wallet Emergency Card",
    dimensionsLabel: '3.375" × 2.125"',
    widthIn: 3.375,
    heightIn: 2.125,
    viewBoxWidth: 1012.5,
    viewBoxHeight: 637.5,
    exportPngWidth: 2025,
    exportPngHeight: 1275,
    description:
      "Standard CR80 size ready for home scissor-cut printing or PVC card printers.",
  },
};

export interface StickerRenderOptions {
  preset: StickerPresetId;
  publicUrl: string;
  tagLabel: string;
  tagType: string;
  holderName?: string;
  bloodGroup?: string;
}

function escapeXml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function truncateText(value: string, maxLen: number): string {
  const trimmed = value.trim();
  if (trimmed.length <= maxLen) return trimmed;
  return `${trimmed.slice(0, maxLen - 1)}…`;
}

export function formatShortFallbackUrl(publicUrl: string): string {
  try {
    const u = new URL(publicUrl);
    return `${u.host}${u.pathname}`;
  } catch {
    return publicUrl.replace(/^https?:\/\//i, "");
  }
}

function buildQrSvgGroup(
  url: string,
  x: number,
  y: number,
  boxSize: number,
  quietZoneModules = 4
): string {
  const qr = QRCode.create(url, { errorCorrectionLevel: "Q" });
  const count = qr.modules.size;
  const totalModules = count + quietZoneModules * 2;
  const cell = boxSize / totalModules;

  const commands: string[] = [];
  for (let row = 0; row < count; row++) {
    for (let col = 0; col < count; col++) {
      if (qr.modules.get(row, col)) {
        const px = (x + (col + quietZoneModules) * cell).toFixed(2);
        const py = (y + (row + quietZoneModules) * cell).toFixed(2);
        const sz = cell.toFixed(2);
        commands.push(`M${px},${py}h${sz}v${sz}h-${sz}z`);
      }
    }
  }

  return `<rect x="${x}" y="${y}" width="${boxSize}" height="${boxSize}" rx="16" fill="#FFFFFF" />
  <path d="${commands.join("")}" fill="#000000" shape-rendering="crispEdges" />`;
}

export function buildStickerSvg(opts: StickerRenderOptions): string {
  const spec = STICKER_PRESETS[opts.preset];
  const shortUrl = formatShortFallbackUrl(opts.publicUrl);
  const safeLabel = escapeXml(truncateText(opts.tagLabel || "Emergency Tag", 26));
  const safeType = escapeXml((opts.tagType || "helmet").toUpperCase());
  const safeShortUrl = escapeXml(shortUrl);

  if (opts.preset === "helmet") {
    const qrBox = buildQrSvgGroup(opts.publicUrl, 34, 34, 292, 4);
    const holderHint = opts.holderName?.trim()
      ? `${escapeXml(truncateText(opts.holderName, 18))} · ${safeLabel}`
      : safeLabel;

    return `<svg xmlns="http://www.w3.org/2000/svg" width="${spec.widthIn}in" height="${spec.heightIn}in" viewBox="0 0 ${spec.viewBoxWidth} ${spec.viewBoxHeight}" role="img" aria-label="Hamraah Helmet Emergency Sticker">
  <rect x="0" y="0" width="900" height="360" rx="26" fill="#0B0E14" />
  <rect x="6" y="6" width="888" height="348" rx="22" fill="none" stroke="#2A3242" stroke-width="2" />
  ${qrBox}
  <rect x="358" y="34" width="508" height="52" rx="10" fill="#DC2626" />
  <text x="378" y="68" fill="#FFFFFF" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="23" font-weight="800" letter-spacing="1.2">HAMRAAH • SCAN IN EMERGENCY</text>
  <text x="358" y="136" fill="#F8FAFC" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="31" font-weight="700">${holderHint}</text>
  <rect x="358" y="156" width="120" height="30" rx="8" fill="#1E293B" stroke="#334155" stroke-width="1.5" />
  <text x="418" y="176" text-anchor="middle" fill="#CBD5E1" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="15" font-weight="700" letter-spacing="1">${safeType}</text>
  <text x="494" y="176" fill="#94A3B8" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="17" font-weight="500">Medical info &amp; family alerts · No app needed</text>
  <rect x="358" y="216" width="508" height="110" rx="12" fill="#111622" stroke="#252E40" stroke-width="1.5" />
  <text x="376" y="246" fill="#94A3B8" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="15" font-weight="700" letter-spacing="0.8">FALLBACK URL (IF CAMERA UNAVAILABLE)</text>
  <text x="376" y="288" fill="#FFFFFF" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="21" font-weight="600">${safeShortUrl}</text>
</svg>`;
  }

  // Wallet Emergency Card (3.375" x 2.125" — CR80)
  const qrBox = buildQrSvgGroup(opts.publicUrl, 634, 152, 336, 4);
  const safeHolder = escapeXml(truncateText(opts.holderName?.trim() || "Emergency Card Holder", 24));
  const showBlood = opts.bloodGroup && opts.bloodGroup.toLowerCase() !== "unknown";
  const safeBlood = showBlood ? escapeXml(opts.bloodGroup!) : "";

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${spec.widthIn}in" height="${spec.heightIn}in" viewBox="0 0 ${spec.viewBoxWidth} ${spec.viewBoxHeight}" role="img" aria-label="Hamraah Wallet Emergency Card">
  <rect x="0" y="0" width="1012.5" height="637.5" rx="30" fill="#FFFFFF" />
  <rect x="3" y="3" width="1006.5" height="631.5" rx="28" fill="none" stroke="#CBD5E1" stroke-width="3" />
  <path d="M0,30 Q0,0 30,0 H982.5 Q1012.5,0 1012.5,30 V106 H0 Z" fill="#DC2626" />
  <text x="42" y="65" fill="#FFFFFF" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="30" font-weight="800" letter-spacing="1.2">HAMRAAH • EMERGENCY CARD</text>
  <rect x="810" y="27" width="160" height="52" rx="12" fill="#0B0F17" />
  <text x="890" y="61" text-anchor="middle" fill="#FFFFFF" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="22" font-weight="800">CALL 112</text>

  <text x="44" y="176" fill="#0F172A" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="40" font-weight="800">${safeHolder}</text>
  <text x="44" y="216" fill="#475569" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="21" font-weight="600">${safeLabel} · ${safeType}</text>

  ${
    showBlood
      ? `<rect x="44" y="246" width="236" height="76" rx="14" fill="#FEF2F2" stroke="#DC2626" stroke-width="3" />
  <text x="64" y="276" fill="#7F1D1D" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="16" font-weight="700">BLOOD GROUP</text>
  <text x="64" y="308" fill="#DC2626" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="30" font-weight="900">${safeBlood}</text>`
      : `<rect x="44" y="246" width="380" height="70" rx="14" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="2" />
  <text x="64" y="289" fill="#334155" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="21" font-weight="700">CRITICAL MEDICAL INFO INSIDE</text>`
  }

  <text x="44" y="370" fill="#0F172A" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="20" font-weight="700">In an emergency:</text>
  <text x="44" y="404" fill="#334155" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="19" font-weight="500">1. Scan QR with any phone camera (no app needed)</text>
  <text x="44" y="436" fill="#334155" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="19" font-weight="500">2. Check allergies, blood group &amp; emergency notes</text>
  <text x="44" y="468" fill="#334155" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="19" font-weight="500">3. Family contacts are alerted on scan</text>

  <rect x="44" y="502" width="556" height="92" rx="14" fill="#0F172A" />
  <text x="64" y="534" fill="#94A3B8" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="15" font-weight="700" letter-spacing="0.8">DIRECT FALLBACK URL</text>
  <text x="64" y="572" fill="#FFFFFF" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="21" font-weight="600">${safeShortUrl}</text>

  <rect x="618" y="136" width="368" height="458" rx="20" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="2" />
  ${qrBox}
  <text x="802" y="534" text-anchor="middle" fill="#0F172A" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="21" font-weight="800" letter-spacing="0.6">SCAN IN EMERGENCY</text>
  <text x="802" y="566" text-anchor="middle" fill="#64748B" font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif" font-size="16" font-weight="600">CR80 PVC / Home Print · 3.375" × 2.125"</text>
</svg>`;
}

export function downloadSvgString(svgString: string, filename: string): void {
  const blob = new Blob([svgString], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export async function downloadSvgAsPng(
  svgString: string,
  widthPx: number,
  heightPx: number,
  filename: string
): Promise<void> {
  const svgBlob = new Blob([svgString], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(svgBlob);

  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = () => reject(new Error("Could not render sticker SVG to PNG"));
      image.src = url;
    });

    const canvas = document.createElement("canvas");
    canvas.width = widthPx;
    canvas.height = heightPx;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Canvas 2D context is unavailable");
    }
    ctx.drawImage(img, 0, 0, widthPx, heightPx);

    const pngBlob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/png", 1.0)
    );
    if (!pngBlob) {
      throw new Error("Failed to encode PNG");
    }

    const pngUrl = URL.createObjectURL(pngBlob);
    const link = document.createElement("a");
    link.href = pngUrl;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(pngUrl);
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function printStickerAtExactSize(
  svgString: string,
  preset: StickerPresetId,
  title: string
): void {
  const spec = STICKER_PRESETS[preset];
  const popup = window.open("", "_blank", "width=820,height=640");
  if (!popup) return;

  popup.document.write(`<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>${escapeXml(title)}</title>
  <style>
    @page { margin: 0.5in; }
    body {
      margin: 0;
      padding: 24px;
      font-family: system-ui, -apple-system, sans-serif;
      background: #f8fafc;
      color: #0f172a;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 16px;
    }
    .meta { font-size: 12px; color: #475569; }
    .cut-guide {
      padding: 2px;
      border: 1px dashed #94a3b8;
      display: inline-block;
      background: #ffffff;
    }
    .cut-guide svg {
      display: block;
      width: ${spec.widthIn}in;
      height: ${spec.heightIn}in;
    }
    @media print {
      body { background: #fff; padding: 0; }
      .meta { display: none; }
    }
  </style>
</head>
<body>
  <div class="meta">${escapeXml(spec.name)} (${spec.dimensionsLabel}) — Print at 100% / Actual Size</div>
  <div class="cut-guide">${svgString}</div>
  <script>window.addEventListener("load", function () { window.print(); });</script>
</body>
</html>`);
  popup.document.close();
}
