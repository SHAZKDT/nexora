import { Badge } from "@/components/ui";
import type { OpportunityStatus, ResearchStatus } from "@/lib/api";

export const RESEARCH_LABEL: Record<ResearchStatus, string> = {
  not_started: "Not started",
  crawled: "Website read",
  in_progress: "In progress",
  researched: "Researched",
  failed: "Failed",
};
const RESEARCH_TONE = { not_started: "slate", crawled: "blue", in_progress: "amber", researched: "green", failed: "red" } as const;

export function ResearchStatusBadge({ status }: { status: ResearchStatus }) {
  return <Badge tone={RESEARCH_TONE[status]}>{RESEARCH_LABEL[status]}</Badge>;
}

export const OPPORTUNITY_LABEL: Record<OpportunityStatus, string> = {
  to_review: "To review",
  accepted: "Accepted",
  rejected: "Rejected only",
  none: "None",
};
