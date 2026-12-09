import { Badge } from "@/components/ui";
import type { ImportIssueType, ImportStatus } from "@/lib/api";

export const STATUS_LABEL: Record<ImportStatus, string> = {
  awaiting_confirmation: "Needs mapping",
  queued: "Queued",
  running: "Importing",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function ImportStatusBadge({ status }: { status: ImportStatus }) {
  const tone =
    status === "completed" ? "green" : status === "failed" ? "red" : status === "awaiting_confirmation" ? "amber" : "blue";
  return <Badge tone={tone}>{STATUS_LABEL[status]}</Badge>;
}

export const ISSUE_LABEL: Record<ImportIssueType, string> = {
  invalid_row: "Invalid row",
  duplicate: "Duplicate (skipped)",
  possible_duplicate: "Possible duplicate",
};

export const FIELD_LABEL: Record<string, string> = {
  company_name: "Company name",
  website: "Website",
  industry: "Industry",
  country: "Country",
  city: "City",
  linkedin_url: "LinkedIn URL",
  notes: "Notes",
};

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const isActive = (status: ImportStatus) => status === "queued" || status === "running";
