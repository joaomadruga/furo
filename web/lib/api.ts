import "server-only";
import { cache } from "react";
import type { Story } from "./types";

const TOKEN = /^[\w-]{20,64}$/;

/** Calls the Python server. The secret stays here, on the server side. */
export async function callApi(path: string, init: RequestInit = {}, patience = 20_000): Promise<Response> {
  const base = (process.env.FURO_API_URL ?? "").replace(/\/$/, "");
  return fetch(`${base}/api${path}`, {
    ...init,
    cache: "no-store",
    headers: { "content-type": "application/json", authorization: `Bearer ${process.env.SITE_SECRET ?? ""}`, ...(init.headers as Record<string, string>) },
    signal: AbortSignal.timeout(patience), // the Sprite may be waking up
  });
}

/** Only our own page may spend a transcription or save someone's number. */
export function fromOurPage(req: Request): boolean {
  const origin = req.headers.get("origin");
  return !!origin && new URL(origin).host === req.headers.get("host");
}

export async function callFuro(token: string, path = "", init: RequestInit = {}): Promise<Response> {
  if (!TOKEN.test(token)) return new Response(null, { status: 404 });
  return callApi(`/stories/${token}${path}`, init);
}

export const getStory = cache(async (token: string): Promise<Story | null> => {
  const r = await callFuro(token);
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`furo answered ${r.status}`);
  return r.json();
});
