import type { Metadata } from "next";
import { Landing } from "@/components/landing";
import { landing } from "@/lib/landing";

export const metadata: Metadata = { title: landing.en.title, description: landing.en.description, alternates: { canonical: "/", languages: { en: "/", "pt-BR": "/pt" } } };

export default function Home() {
  return <Landing initial="en" />;
}
