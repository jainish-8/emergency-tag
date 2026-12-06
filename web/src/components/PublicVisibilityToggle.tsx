export function PublicVisibilityToggle({
  label,
  isPublic,
  onToggle,
  disabled = false,
}: {
  label: string;
  isPublic: boolean;
  onToggle: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={isPublic}
      aria-label={`Toggle public visibility for ${label}`}
      disabled={disabled}
      onClick={onToggle}
      className="group inline-flex items-center gap-2 rounded-md px-1.5 py-1 text-xs transition-colors duration-150 hover:bg-white/[0.04] focus:outline-none focus:ring-1 focus:ring-white/25 disabled:cursor-not-allowed disabled:opacity-50"
    >
      <span className={isPublic ? "text-[#a1a1aa]" : "text-[#71717a]"}>
        {isPublic ? "Public" : "Hidden"}
      </span>
      <span
        aria-hidden="true"
        className={`relative inline-flex h-4 w-7 shrink-0 items-center rounded-full border transition-colors duration-150 ${
          isPublic
            ? "border-[#4cc38a]/50 bg-[#4cc38a]/25"
            : "border-white/12 bg-[#111214]"
        }`}
      >
        <span
          className={`inline-block h-2.5 w-2.5 rounded-full transition-transform duration-150 ${
            isPublic
              ? "translate-x-3.5 bg-[#4cc38a]"
              : "translate-x-0.5 bg-[#71717a]"
          }`}
        />
      </span>
    </button>
  );
}
