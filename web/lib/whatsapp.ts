import "server-only";

/** Opens a chat with nino with the first message written. Sending it starts the welcome. */
export function chatUrl(text: string): string {
  const number = (process.env.WHATSAPP_NUMBER ?? "").replace(/\D/g, "");
  if (!number) throw new Error("Set WHATSAPP_NUMBER: the landing page needs it when nino cannot write first.");
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}
