import { callNino } from "@/lib/api";

const POST_ACTIONS = new Set(["visit", "quiz", "feedback", "challenge"]);
type Params = { params: Promise<{ token: string; action: string }> };

async function forward(token: string, action: string, init?: RequestInit): Promise<Response> {
  try {
    const r = await callNino(token, `/${action}`, init);
    if (r.status === 204) return new Response(null, { status: 204 });
    return new Response(await r.text(), { status: r.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ error: "unavailable" }, { status: 502 });
  }
}

export async function GET(_: Request, { params }: Params) {
  const { token, action } = await params;
  return action === "challenge" ? forward(token, action) : new Response(null, { status: 404 });
}

export async function POST(req: Request, { params }: Params) {
  const { token, action } = await params;
  if (!POST_ACTIONS.has(action)) return new Response(null, { status: 404 });
  const body = await req.text();
  if (body.length > 1000) return new Response(null, { status: 413 });
  return forward(token, action, { method: "POST", body });
}
