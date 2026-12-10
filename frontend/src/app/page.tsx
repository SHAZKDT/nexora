import Link from "next/link";

import { Badge, Card } from "@/components/ui";

const STEPS = [
  { title: "Import companies", body: "Upload Excel or CSV lists. Duplicates are detected by domain and name." },
  { title: "Find & crawl websites", body: "Locate official sites and read permitted public pages, respecting robots.txt." },
  { title: "Understand each company", body: "Local AI extracts activities, products, industries and signals, with evidence." },
  { title: "Match your ICP", body: "Deterministic, weighted scoring against your Ideal Customer Profile." },
  { title: "Surface opportunities", body: "Evidence-backed hypotheses and research reports for salespeople to review." },
];

export default function LandingPage() {
  return (
    <div className="py-6">
      <p className="text-sm font-medium text-brand-700">Nexora</p>
      <h1 className="mt-2 max-w-2xl text-3xl font-semibold tracking-tight text-slate-900">
        Sales research on autopilot, backed by evidence.
      </h1>
      <p className="mt-3 max-w-2xl text-slate-600">
        Nexora researches the companies on your lists, using AI models that run on your own hardware, and
        shows which ones fit your Ideal Customer Profile and why. Every finding links to its source, and
        anything it can&apos;t verify is marked as unknown rather than guessed.
      </p>
      <div className="mt-6 flex gap-3">
        <Link
          href="/dashboard"
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700"
        >
          Open dashboard
        </Link>
        <Link
          href="/companies"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Companies
        </Link>
      </div>

      <h2 className="mt-12 text-sm font-semibold uppercase tracking-wide text-slate-500">How it works</h2>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {STEPS.map((step, i) => (
          <Card key={step.title} className="px-5 py-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-400">Step {i + 1}</span>
              <Badge tone="green">Available</Badge>
            </div>
            <h3 className="mt-2 font-medium text-slate-900">{step.title}</h3>
            <p className="mt-1 text-sm text-slate-600">{step.body}</p>
          </Card>
        ))}
      </div>
      <p className="mt-6 text-sm text-slate-500">
        Available now: platform health on the dashboard, and managing companies, importing them from Excel or CSV files, researching their websites, AI analysis with a model running on your own hardware, ICP qualification, and evidence-backed sales opportunities to review.
      </p>
    </div>
  );
}
