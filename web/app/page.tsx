import type { Metadata } from "next";
import { Landing } from "@/components/landing";
import { landing } from "@/lib/landing";
import { chatUrl } from "@/lib/whatsapp";

export const metadata: Metadata = { title: landing.en.title, description: landing.en.description, alternates: { canonical: "/", languages: { en: "/", "pt-BR": "/pt" } } };

chatUrl(""); // without WHATSAPP_NUMBER the build stops here, and not at the last step of the form

export default function Home() {
  return <Landing initial="en" />;
}
