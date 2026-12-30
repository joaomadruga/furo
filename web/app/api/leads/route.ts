import { callApi, fromOurPage } from "@/lib/api";
import { landing } from "@/lib/landing";
import { chatUrl } from "@/lib/whatsapp";

/** Saves the phone and what the person wants, and answers with the link that opens WhatsApp. */
export async function POST(req: Request) {
  if (!fromOurPage(req)) return new Response(null, { status: 403 });
  const text = await req.text();
  if (text.length > 8000) return new Response(null, { status: 413 });
  try {
    const { phone, about, language } = JSON.parse(text);
    const source = req.headers.get("x-real-ip") ?? "";
    const r = await callApi("/signup/lead", { method: "POST", body: JSON.stringify({ phone: String(phone), about: String(about), language: language === "pt" ? "pt" : "en", source }) });
    if (!r.ok) return new Response(null, { status: r.status === 422 || r.status === 429 ? r.status : 502 });
    const lead = await r.json();
    if (lead.status !== "saved") return Response.json({ status: lead.status });
    // `seal` is made of characters nobody sees. It sits inside the sentence because apps trim the ends of a message.
    return Response.json({ status: "saved", canInvite: lead.can_invite, chat: { en: chatUrl(landing.en.message(lead.seal), lead.whatsapp), pt: chatUrl(landing.pt.message(lead.seal), lead.whatsapp) } });
  } catch {
    return new Response(null, { status: 502 });
  }
}
