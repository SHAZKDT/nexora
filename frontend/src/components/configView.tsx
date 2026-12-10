"use client";

import { useEffect, useState } from "react";

import { Card, CardHeader, ErrorState, LoadingState } from "@/components/ui";

const LABEL = (key: string) => key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** Read-only view of configuration that comes from environment variables. */
export function ConfigView({
  title,
  load,
  children,
}: {
  title: string;
  load: () => Promise<Record<string, string | number | boolean>>;
  children?: React.ReactNode;
}) {
  const [data, setData] = useState<Record<string, string | number | boolean> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fetchData = () =>
    load()
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load the settings"));
  useEffect(() => {
    void fetchData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (error) return <ErrorState message={error} onRetry={() => void fetchData()} />;
  if (!data) return <LoadingState />;
  const { source, ...rest } = data;
  return (
    <Card className="max-w-3xl">
      <CardHeader title={title} />
      <div className="px-5 py-4">
        {children}
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {Object.entries(rest).map(([k, v]) => (
            <div key={k} className="flex justify-between gap-3 border-b border-slate-50 py-1">
              <dt className="text-slate-500">{LABEL(k)}</dt>
              <dd className="text-right font-medium text-slate-800">{typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-4 text-xs text-slate-500">{String(source)}</p>
      </div>
    </Card>
  );
}
