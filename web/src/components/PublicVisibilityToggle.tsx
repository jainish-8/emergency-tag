import { Eye, EyeOff } from "lucide-react";

interface PublicVisibilityToggleProps {
  label: string;
  isPublic: boolean;
  onToggle: () => void;
  disabled?: boolean;
}

export function PublicVisibilityToggle({
  label,
  isPublic,
  onToggle,
  disabled = false,
}: PublicVisibilityToggleProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={isPublic}
      aria-label={`Toggle public visibility for ${label}`}
      disabled={disabled}
      onClick={onToggle}
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:cursor-not-allowed disabled:opacity-50 ${
        isPublic
          ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-300 hover:bg-emerald-500/20"
          : "border-white/10 bg-white/[0.03] text-slate-400 hover:border-white/20 hover:text-slate-200"
      }`}
    >
      {isPublic ? (
        <Eye className="h-3 w-3 text-emerald-400" strokeWidth={2} />
      ) : (
        <EyeOff className="h-3 w-3 text-slate-500" strokeWidth={2} />
      )}
      <span>{isPublic ? "Public" : "Private"}</span>
    </button>
  );
}
