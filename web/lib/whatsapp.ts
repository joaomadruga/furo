import "server-only";

/** Opens a chat with nino with the first message written. Sending it starts the welcome. */
export function chatUrl(text: string, current = ""): string {
  // `current` comes from the server, which knows the number in use. The setting here is only for when it does not say
  const number = (current || process.env.WHATSAPP_NUMBER || "").replace(/\D/g, "");
  if (!number) throw new Error("Set WHATSAPP_NUMBER: the landing page sends people there.");
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}
