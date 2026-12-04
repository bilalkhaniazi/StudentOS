"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/empty-state";
import { getCareers, getJobs, getMe, refreshJobs } from "@/lib/api";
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
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [careers, setCareers] = useState<Career[]>([]);
  const [payload, setPayload] = useState<JobsListResponse | null>(null);
  const [career, setCareer] = useState("");
  const [source, setSource] = useState("");
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState("");

  async function load(nextCareer: string, nextSource: string, nextQ: string) {
    setLoading(true);
    setError(null);
    try {
      const [p, c, jobs] = await Promise.all([
        getMe(),
        getCareers(),
        getJobs({
          career: nextCareer || undefined,
          source: nextSource || undefined,
          q: nextQ || undefined,
          limit: 120,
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

  async function onRefreshBoards() {
    setRefreshing(true);
    try {
      const res = await refreshJobs();
      await load(career, source, query);
      if (res.refreshed) {
        toast.success(`Refreshed ${res.jobCount} openings from free public job boards.`);
      } else {
        toast.message(res.message || "Kept existing job listings.");
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not refresh job boards.");
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("career") || "";
    setCareer(fromUrl);
    load(fromUrl, "", "");
  }, []);

  const targetHint = useMemo(() => {
    if (!profile?.targetCareer) return null;
    return careers.find((c) => c.id === profile.targetCareer)?.label ?? profile.targetCareer;
  }, [profile, careers]);

  const sources = payload?.sources ?? payload?.meta?.sources ?? [];

  if (loading && !payload) return <Skeleton className="h-64 w-full" />;
  if (error && !payload) return <ErrorState body={error} onRetry={() => load(career, source, query)} />;

  return (
    <div className="space-y-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-medium tracking-[0.2em] uppercase text-muted-foreground">
            Job board
          </p>
          <h1 className="mt-2 font-heading text-3xl">Openings for your path</h1>
          <p className="mt-2 max-w-2xl text-muted-foreground">
            Public listings aggregated from multiple free job boards (Himalayas, Jobicy, Remotive,
            RemoteOK, Working Nomads, and Arbeitnow), mapped to Data, Cloud, Backend, and ML paths.
            Open a listing on its original board to apply.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={refreshing}
          onClick={onRefreshBoards}
          className="w-fit gap-1.5"
        >
          <RefreshCw className={cn("size-3.5", refreshing && "animate-spin")} />
          {refreshing ? "Refreshing boards…" : "Refresh boards"}
        </Button>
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
                load(id, source, query);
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

      <div className="space-y-3">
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
                  load(opt.id, source, query);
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
              load(career, source, draft);
            }}
          >
            <Input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Search title, company, or location"
            />
            <Button type="submit" variant="secondary">
              Search
            </Button>
          </form>
        </div>

        {sources.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Boards:
            </span>
            <Button
              type="button"
              size="sm"
              variant={source === "" ? "secondary" : "ghost"}
              onClick={() => {
                setSource("");
                load(career, "", query);
              }}
            >
              All boards
            </Button>
            {sources.map((board) => (
              <Button
                key={board.id}
                type="button"
                size="sm"
                variant={source === board.id ? "secondary" : "ghost"}
                onClick={() => {
                  setSource(board.id);
                  load(career, board.id, query);
                }}
              >
                {board.label} ({board.count})
              </Button>
            ))}
          </div>
        ) : null}
      </div>

      {payload?.meta?.attribution ? (
        <p className="text-xs text-muted-foreground">
          {payload.meta.attribution}
          {payload.meta.fetchedAt
            ? ` Updated ${new Date(payload.meta.fetchedAt).toLocaleString()}.`
            : null}{" "}
          Showing {payload.count} of {payload.totalMatched ?? payload.totalInSnapshot} matching
          openings ({payload.totalInSnapshot} total across {sources.length || 1} board
          {sources.length === 1 ? "" : "s"}).
        </p>
      ) : null}

      {!payload?.jobs.length ? (
        <EmptyState
          title="No openings in this filter"
          body="Try another career path, switch back to All boards, clear the search, or click Refresh boards."
        />
      ) : (
        <div className="grid gap-4">
          {payload.jobs.map((job) => {
            const boardName = job.sourceLabel || job.source || "Board";
            return (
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
                      className={cn(buttonVariants({ size: "sm" }), "w-fit gap-1.5")}
                    >
                      View on {boardName}
                      <ExternalLink className="size-3.5" />
                    </a>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {job.careerIds.map((id) => (
                      <Badge key={id} variant="secondary">
                        {careerLabel(id, careers)}
                      </Badge>
                    ))}
                    <Badge variant="outline">{boardName}</Badge>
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
            );
          })}
        </div>
      )}
    </div>
  );
}
