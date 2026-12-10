"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type DragEvent, useCallback, useEffect, useRef, useState } from "react";

import { formatBytes, ImportStatusBadge, isActive } from "@/components/imports";
import { Alert, Card, CardHeader, PageHeader, ProgressBar } from "@/components/ui";
import { importsApi, type ImportJob, type Page, uploadImport } from "@/lib/api";

const ACCEPT = ".csv,.xlsx,.xls";
const ALLOWED = /\.(csv|xlsx|xls)$/i;

export default function ImportsPage() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState<{ name: string; percent: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<Page<ImportJob> | null>(null);

  const loadHistory = useCallback(async () => {
    try {
      setHistory(await importsApi.list({ limit: 50 }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load import history");
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  // Refresh while any import is still running.
  const running = history?.items.some((j) => isActive(j.status)) ?? false;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void loadHistory(), 2000);
    return () => clearInterval(timer);
  }, [running, loadHistory]);

  async function start(file: File) {
    setError(null);
    if (!ALLOWED.test(file.name)) {
      setError("Choose a .csv, .xlsx or .xls file.");
      return;
    }
    setUploading({ name: file.name, percent: 0 });
    try {
      const job = await uploadImport(file, (percent) => setUploading({ name: file.name, percent }));
      router.push(`/imports/${job.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
      setUploading(null);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void start(file);
  }

  return (
    <>
      <PageHeader
        title="Imports"
        description="Upload a spreadsheet of companies. You'll preview it and choose the columns before anything is imported."
      />

      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}

      <Card className="mb-8">
        <div
          role="button"
          tabIndex={0}
          aria-label="Upload a spreadsheet"
          onClick={() => !uploading && inputRef.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && !uploading && inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={
            "m-4 flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-12 text-center transition-colors " +
            (dragging ? "border-brand-600 bg-brand-50" : "border-slate-300 hover:border-slate-400 hover:bg-slate-50")
          }
        >
          {uploading ? (
            <div className="w-full max-w-sm">
              <p className="mb-2 text-sm font-medium text-slate-700">Uploading {uploading.name}…</p>
              <ProgressBar percent={uploading.percent} label="Upload progress" />
              <p className="mt-2 text-xs text-slate-500">
                {uploading.percent < 100 ? `${uploading.percent}%` : "Checking the file and reading the rows…"}
              </p>
            </div>
          ) : (
            <>
              <p className="text-sm font-medium text-slate-800">Drag and drop a spreadsheet here</p>
              <p className="mt-1 text-sm text-slate-500">or click to choose a file</p>
              <p className="mt-3 text-xs text-slate-400">
                CSV, XLSX or XLS · first row must be the column headers · macros are never run
              </p>
            </>
          )}
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPT}
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void start(file);
            }}
          />
        </div>
      </Card>

      <Card>
        <CardHeader title="Import history" />
        <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3 font-medium">File</th>
              <th className="px-5 py-3 font-medium">Uploaded</th>
              <th className="px-5 py-3 font-medium">Status</th>
              <th className="px-5 py-3 text-right font-medium">Imported</th>
              <th className="px-5 py-3 text-right font-medium">Duplicates</th>
              <th className="px-5 py-3 text-right font-medium">Invalid</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {history?.items.map((job) => (
              <tr key={job.id} className="hover:bg-slate-50">
                <td className="px-5 py-3">
                  <Link href={`/imports/${job.id}`} className="font-medium text-brand-700 hover:underline">
                    {job.uploaded_file.original_filename}
                  </Link>
                  <p className="text-xs text-slate-500">
                    {job.total_rows.toLocaleString()} rows · {formatBytes(job.uploaded_file.size_bytes)}
                  </p>
                </td>
                <td className="px-5 py-3 text-slate-600">{new Date(job.created_at).toLocaleString()}</td>
                <td className="w-48 px-5 py-3">
                  <ImportStatusBadge status={job.status} />
                  {isActive(job.status) && (
                    <div className="mt-2">
                      <ProgressBar percent={job.progress_percent} label={`${job.uploaded_file.original_filename} progress`} />
                    </div>
                  )}
                </td>
                <td className="px-5 py-3 text-right tabular-nums text-slate-700">
                  {job.created_rows.toLocaleString()}
                  {job.possible_duplicate_rows > 0 && (
                    <p className="text-xs text-amber-700">{job.possible_duplicate_rows} to review</p>
                  )}
                </td>
                <td className="px-5 py-3 text-right tabular-nums text-slate-700">{job.duplicate_rows.toLocaleString()}</td>
                <td className="px-5 py-3 text-right tabular-nums text-slate-700">{job.error_rows.toLocaleString()}</td>
              </tr>
            ))}
            {history && history.items.length === 0 && (
              <tr>
                <td colSpan={6} className="px-5 py-10 text-center text-slate-500">
                  No imports yet. Upload a CSV or Excel file above to add companies in bulk.
                </td>
              </tr>
            )}
            {!history && !error && (
              <tr>
                <td colSpan={6} className="px-5 py-10 text-center text-slate-400">
                  Loading imports…
                </td>
              </tr>
            )}
          </tbody>
        </table>
        </div>
      </Card>
    </>
  );
}
