import type { Metadata } from "next";
import { Landing } from "@/components/landing";
import { landing } from "@/lib/landing";

export const metadata: Metadata = { title: landing.pt.title, description: landing.pt.description, alternates: { canonical: "/pt", languages: { en: "/", "pt-BR": "/pt" } } };

export default function Inicio() {
  return <Landing initial="pt" />;
}
