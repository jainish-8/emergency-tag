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
          className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-white/[0.08] hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Control Center
        </Link>
      </div>
      <ProfileControlCenter initialProfileId={isNew ? undefined : id} forceNew={isNew} />
    </div>
  );
}
