"use client";

import { HeartPulse } from "lucide-react";
import { PageHeader } from "@/components/ui";
import CollectionHealth from "@/components/health/CollectionHealth";
import SummaryHealth from "@/components/health/SummaryHealth";

export default function HealthPage() {
  return (
    <div className="mx-auto w-full max-w-[1200px] space-y-10 px-8 py-8 pb-20">
      <PageHeader
        eyebrow="Diagnostics"
        title="Data health"
        description="Whether the dashboard is up to date, and what it could not read."
        icon={<HeartPulse size={20} strokeWidth={2.25} />}
      />
      <CollectionHealth />
      <SummaryHealth />
    </div>
  );
}
