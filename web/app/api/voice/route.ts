import { callApi, fromOurPage } from "@/lib/api";

export const maxDuration = 60;

/** Passes the recording to the Python server, which asks OpenAI for the text. Nothing is saved on the way. */
export async function POST(req: Request) {
  if (!fromOurPage(req)) return new Response(null, { status: 403 });
  if (Number(req.headers.get("content-length") ?? 0) > 4_000_000) return new Response(null, { status: 413 });
  try {
    const language = new URL(req.url).searchParams.get("language") === "pt" ? "pt" : "en";
    const source = encodeURIComponent(req.headers.get("x-real-ip") ?? "");
    const r = await callApi(`/signup/voice?language=${language}&source=${source}`, { method: "POST", body: await req.arrayBuffer(), headers: { "content-type": req.headers.get("content-type") ?? "" } }, 55_000);
    return r.ok ? Response.json(await r.json()) : new Response(null, { status: r.status === 422 || r.status === 429 ? r.status : 502 });
  } catch {
    return new Response(null, { status: 502 });
  }
}
