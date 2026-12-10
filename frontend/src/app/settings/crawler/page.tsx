"use client";

import { ConfigView } from "@/components/configView";
import { PageHeader } from "@/components/ui";
import { settingsApi } from "@/lib/api";

export default function CrawlerSettingsPage() {
  return (
    <>
      <PageHeader
        title="Crawler"
        description="How company websites are read: only the company's own domains, robots.txt respected, no logins, CAPTCHAs or paywalls bypassed, private networks blocked."
      />
      <ConfigView title="Effective configuration" load={settingsApi.crawler} />
    </>
  );
}
