/** The same rules as nino/flows/signup.py, which has the last word. */
const MOBILE = /^[1-9]{2}9\d{8}$/;

/** What was typed, without the +55 (even twice), the zero before the area code and the marks. */
export function national(typed: string): string {
  let d = typed.replace(/\D/g, "").replace(/^00/, "");
  if (abroad(typed) && d.startsWith("55")) d = d.slice(2);
  while (d.length > 11 && d.startsWith("55")) d = d.slice(2);
  return d.replace(/^0/, "");
}

export const isMobile = (d: string) => MOBILE.test(d);

/** Written with a country code. Contacts copied from other apps may start with an invisible mark. */
export const abroad = (typed: string) => /^[^\d+]*(\+|00)/.test(typed);

/** The number as +country…, or null when something is missing. Without a country code it is Brazilian. */
export function whole(typed: string, language: "en" | "pt"): string | null {
  const all = typed.replace(/\D/g, "").replace(/^00/, ""), coded = abroad(typed), brazil = all.startsWith("55");
  let d = national(typed);
  // WhatsApp still shows many Brazilian numbers without the ninth digit. Without +55, in English, it could be a number of another country
  if (/^[1-9]{2}[6-9]\d{7}$/.test(d) && (coded ? brazil : language === "pt" || all.length > 11)) d = `${d.slice(0, 2)}9${d.slice(2)}`;
  if (isMobile(d) && (!coded || brazil || language === "pt")) return `+55${d}`; // in Portuguese, "+41 99999-0000" is an area code after a + that was not needed
  return coded && !brazil && /^[1-9]\d{7,14}$/.test(all) ? `+${all}` : null;
}
