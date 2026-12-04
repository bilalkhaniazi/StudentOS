import { API_BASE, ensureProfile, passThrough, unauthorized } from "@/lib/me-server";

export async function GET(request: Request) {
  const { profile, error } = await ensureProfile();
  if (error || !profile) return error ?? unauthorized();
  const url = new URL(request.url);
  const career = url.searchParams.get("career") || "";
  const page = url.searchParams.get("page") || "0";
  const res = await fetch(
    `${API_BASE}/api/profiles/${encodeURIComponent(profile.syntheticId)}/career-projects?career=${encodeURIComponent(career)}&page=${encodeURIComponent(page)}`
  );
  return passThrough(res, await res.text());
}
