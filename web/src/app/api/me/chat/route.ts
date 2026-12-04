import { NextRequest } from "next/server";
import { API_BASE, ensureProfile, passThrough, unauthorized } from "@/lib/me-server";

export async function GET(request: NextRequest) {
  const { profile, error } = await ensureProfile();
  if (error || !profile) return error ?? unauthorized();
  const currentPath = request.nextUrl.searchParams.get("currentPath") || "/";
  const res = await fetch(
    `${API_BASE}/api/profiles/${encodeURIComponent(profile.syntheticId)}/chat/starter?currentPath=${encodeURIComponent(currentPath)}`
  );
  return passThrough(res, await res.text());
}

export async function POST(request: NextRequest) {
  const { profile, error } = await ensureProfile();
  if (error || !profile) return error ?? unauthorized();
  const body = await request.text();
  const res = await fetch(
    `${API_BASE}/api/profiles/${encodeURIComponent(profile.syntheticId)}/chat`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
    }
  );
  return passThrough(res, await res.text());
}
