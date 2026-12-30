import { callApi, fromOurPage } from "@/lib/api";

export async function POST(req: Request) {
  if (!fromOurPage(req)) return new Response(null, { status: 403 });
  const text = await req.text();
  if (text.length > 200) return new Response(null, { status: 413 });
  try {
    const { phone } = JSON.parse(text);
    const source = req.headers.get("x-real-ip") ?? "";
    const r = await callApi("/signup", { method: "POST", body: JSON.stringify({ phone: String(phone), source }) });
    return r.ok ? Response.json(await r.json()) : new Response(null, { status: r.status === 422 || r.status === 429 ? r.status : 502 });
  } catch {
    return new Response(null, { status: 502 });
  }
}
