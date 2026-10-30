"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ExternalLink } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/empty-state";
import { getCareers, getJobs, getMe } from "@/lib/api";
import type { Career, JobsListResponse, StudentProfile } from "@/lib/types";
import { cn } from "@/lib/utils";

const CAREER_FILTERS = [
  { id: "", label: "All four paths" },
  { id: "data-engineer", label: "Data Engineer" },
  { id: "cloud-engineer", label: "Cloud Engineer" },
  { id: "backend-engineer", label: "Backend Engineer" },
  { id: "ml-engineer", label: "ML Engineer" },
] as const;

function careerLabel(id: string, careers: Career[]) {
  return careers.find((c) => c.id === id)?.shortLabel || id;
}

export default function JobsPage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [careers, setCareers] = useState<Career[]>([]);
  const [payload, setPayload] = useState<JobsListResponse | null>(null);
  const [career, setCareer] = useState("");
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState("");

  async function load(nextCareer: string, nextQ: string) {
    setLoading(true);
    setError(null);
    try {
      const [p, c, jobs] = await Promise.all([
        getMe(),
        getCareers(),
        getJobs({
          career: nextCareer || undefined,
          q: nextQ || undefined,
          limit: 60,
        }),
      ]);
      setProfile(p);
      setCareers(c);
      setPayload(jobs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load jobs.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("career") || "";
    setCareer(fromUrl);
    load(fromUrl, "");
  }, []);

  const targetHint = useMemo(() => {
    if (!profile?.targetCareer) return null;
    return careers.find((c) => c.id === profile.targetCareer)?.label ?? profile.targetCareer;
  }, [profile, careers]);

  if (loading && !payload) return <Skeleton className="h-64 w-full" />;
  if (error && !payload) return <ErrorState body={error} onRetry={() => load(career, query)} />;

  return (
    <div className="space-y-8">
      <div>
        <p className="text-xs font-medium tracking-[0.2em] uppercase text-muted-foreground">
          Job board
        </p>
        <h1 className="mt-2 font-heading text-3xl">Openings for your path</h1>
        <p className="mt-2 max-w-2xl text-muted-foreground">
          Public listings from The Muse, filtered to Data, Cloud, Backend, and ML titles. StudentOS
          is not a job board — open the Muse link to apply.
        </p>
      </div>

      {targetHint ? (
        <Alert>
          <AlertTitle>Your Career target</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-2">
            <span>{targetHint}</span>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => {
                const id = profile?.targetCareer || "";
                setCareer(id);
                load(id, query);
              }}
            >
              Show matching jobs
            </Button>
            <Link className="text-sm underline underline-offset-2" href="/career">
              Back to Career
            </Link>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
        <div className="flex flex-wrap gap-2">
          {CAREER_FILTERS.map((opt) => (
            <Button
              key={opt.id || "all"}
              type="button"
              size="sm"
              variant={career === opt.id ? "default" : "outline"}
              onClick={() => {
                setCareer(opt.id);
                load(opt.id, query);
              }}
            >
              {opt.label}
              {opt.id && payload?.careerCounts?.[opt.id] != null
                ? ` (${payload.careerCounts[opt.id]})`
                : null}
            </Button>
          ))}
        </div>
        <form
          className="flex w-full max-w-md gap-2 lg:ml-auto"
          onSubmit={(e) => {
            e.preventDefault();
            setQuery(draft);
            load(career, draft);
          }}
        >
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Search title or company"
          />
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </div>

      {payload?.meta?.attribution ? (
        <p className="text-xs text-muted-foreground">
          {payload.meta.attribution}
          {payload.meta.fetchedAt
            ? ` Snapshot ${new Date(payload.meta.fetchedAt).toLocaleString()}.`
            : null}{" "}
          Showing {payload.count} of {payload.totalInSnapshot} mapped openings.
        </p>
      ) : null}

      {!payload?.jobs.length ? (
        <EmptyState
          title="No openings in this filter"
          body="Try another career path, clear the search, or refresh the Muse snapshot later."
        />
      ) : (
        <div className="grid gap-4">
          {payload.jobs.map((job) => (
            <Card key={job.id}>
              <CardHeader className="space-y-3">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <CardTitle className="font-heading text-xl">{job.title}</CardTitle>
                    <CardDescription className="mt-1">
                      {job.company}
                      {job.locations?.length ? ` · ${job.locations.join(", ")}` : ""}
                    </CardDescription>
                  </div>
                  <a
                    href={job.sourceUrl}
                    target="_blank"
                    rel="noreferrer"
                    className={cn(buttonVariants({ size: "sm" }), "gap-1.5")}
                  >
                    View on The Muse
                    <ExternalLink className="size-3.5" />
                  </a>
                </div>
                <div className="flex flex-wrap gap-2">
                  {job.careerIds.map((id) => (
                    <Badge key={id} variant="secondary">
                      {careerLabel(id, careers)}
                    </Badge>
                  ))}
                  {job.levels?.map((level) => (
                    <Badge key={level} variant="outline">
                      {level}
                    </Badge>
                  ))}
                </div>
              </CardHeader>
              {job.snippet ? (
                <CardContent>
                  <p className="text-sm leading-relaxed text-muted-foreground">{job.snippet}</p>
                </CardContent>
              ) : null}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
