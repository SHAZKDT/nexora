"use client";

import { useEffect, useState } from "react";

import { ConfigView } from "@/components/configView";
import { Badge, PageHeader } from "@/components/ui";
import { api, settingsApi, type SystemStatus } from "@/lib/api";

export default function AiSettingsPage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  useEffect(() => {
    api
      .systemStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);
  const ai = status?.components.ai;
  return (
    <>
      <PageHeader
        title="AI model"
        description="The local model used for company research and opportunity discovery. No data is sent to external AI providers."
      />
      <ConfigView title="Effective configuration" load={settingsApi.ai}>
        {ai && (
          <p className="mb-4 flex items-center gap-2 text-sm">
            <Badge tone={ai.status === "ok" ? "green" : "red"}>{ai.status === "ok" ? "Model reachable" : "Model unavailable"}</Badge>
            <span className="text-slate-500">{ai.detail}</span>
          </p>
        )}
      </ConfigView>
    </>
  );
}
