import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { ProfileControlCenter } from "../components/ProfileControlCenter";

export function ProfileDetailPage() {
  const { id } = useParams<{ id: string }>();
  const isNew = !id || id === "new";

  return (
    <div className="space-y-4">
      <div>
        <Link
          to="/dashboard"
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.08] bg-[#16171a] px-3 text-xs font-medium text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef]"
        >
          <ArrowLeft className="h-4 w-4" strokeWidth={1.5} />
          <span>Back to profile</span>
        </Link>
      </div>
      <ProfileControlCenter initialProfileId={isNew ? undefined : id} forceNew={isNew} />
    </div>
  );
}
