import type {
  Career,
  CareerPathPayload,
  CareerProjectIdea,
  CareerSurveyAnswers,
  CatalogCourse,
  CatalogProgram,
  ChatResponse,
  ChatStarterResponse,
  JobsListResponse,
  Meta,
  ResumeImportResult,
  StudentProfile,
  TranscriptImportResult,
} from "./types";

async function parseError(res: Response): Promise<string> {
  const text = await res.text();
  try {
    const json = JSON.parse(text) as { detail?: string };
    if (json.detail) return json.detail;
  } catch {
    /* use text */
  }
  return text || res.statusText;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) throw new Error(await parseError(res));
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const getMeta = () => api<Meta>("/api/meta");
export const getMe = () => api<StudentProfile>("/api/me");
export const updateMe = (body: Partial<StudentProfile>) =>
  api<StudentProfile>("/api/me", {
    method: "PUT",
    body: JSON.stringify(body),
  });
export const setMyCareer = (targetCareer: string) =>
  api<StudentProfile>("/api/me/career", {
    method: "PUT",
    body: JSON.stringify({ targetCareer }),
  });
export const getCareerPath = () => api<CareerPathPayload>("/api/me/career-path");
export const getCareerProjects = (career: string, page = 0) =>
  api<{ careerId: string; page: number; projects: CareerProjectIdea[] }>(
    `/api/me/career-projects?career=${encodeURIComponent(career)}&page=${page}`
  );
export const submitCareerSurvey = (
  answers: CareerSurveyAnswers,
  confirmCareerId?: string | null
) =>
  api<CareerPathPayload>("/api/me/career-survey", {
    method: "POST",
    body: JSON.stringify({ answers, confirmCareerId: confirmCareerId ?? null }),
  });
export const getCareers = () => api<Career[]>("/api/careers");
export const getJobs = (params: { career?: string; source?: string; q?: string; limit?: number } = {}) => {
  const q = new URLSearchParams();
  if (params.career) q.set("career", params.career);
  if (params.source) q.set("source", params.source);
  if (params.q) q.set("q", params.q);
  if (params.limit) q.set("limit", String(params.limit));
  const suffix = q.toString() ? `?${q}` : "";
  return api<JobsListResponse>(`/api/jobs${suffix}`);
};
export const refreshJobs = () =>
  api<{ refreshed: boolean; jobCount: number; message?: string }>("/api/jobs/refresh", {
    method: "POST",
  });
export const getChatStarter = (currentPath: string) =>
  api<ChatStarterResponse>(`/api/me/chat?currentPath=${encodeURIComponent(currentPath)}`);
export const sendChatMessage = (body: {
  message: string;
  currentPath: string;
  history: { role: "user" | "assistant"; content: string }[];
}) =>
  api<ChatResponse>("/api/me/chat", {
    method: "POST",
    body: JSON.stringify(body),
  });
export const getPrograms = () => api<CatalogProgram[]>("/api/programs");
export const getCourses = (params: Record<string, string | undefined> = {}) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v) q.set(k, v);
  }
  const suffix = q.toString() ? `?${q}` : "";
  return api<{ count: number; courses: CatalogCourse[] }>(`/api/courses${suffix}`);
};
export const getCourse = (code: string) =>
  api<CatalogCourse>(`/api/courses/${encodeURIComponent(code)}`);

export async function importTranscript(file: File) {
  const body = new FormData();
  body.append("file", file);
  return api<TranscriptImportResult>("/api/me/transcript", { method: "POST", body });
}

export async function importResume(file: File) {
  const body = new FormData();
  body.append("file", file);
  return api<ResumeImportResult>("/api/me/resume", { method: "POST", body });
}

export function courseHref(code: string) {
  return `/courses/${encodeURIComponent(code.replaceAll(" ", "-"))}`;
}

export function careerLabel(id: string | null | undefined, careers: Career[]) {
  return careers.find((c) => c.id === id)?.label ?? null;
}
