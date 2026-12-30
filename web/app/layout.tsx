import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import type { ReactNode } from "react";
import "./globals.css";

const headline = localFont({ src: "./fonts/Lit.woff2", weight: "200 900", variable: "--font-headline" });
const text = localFont({ src: "./fonts/Sch.woff2", weight: "400 900", variable: "--font-text" });
const display = localFont({ src: "./fonts/Gab.woff2", weight: "400 900", variable: "--font-display" });
const mono = localFont({ src: "./fonts/GM.woff2", weight: "100 900", variable: "--font-mono" });

export const metadata: Metadata = {
  title: "nino: the news you want, early every day",
  description: "Say out loud what you want to follow and get up to three stories each morning on WhatsApp, always with the source.",
};
export const viewport: Viewport = { themeColor: "#A9D2FF" };

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${headline.variable} ${text.variable} ${display.variable} ${mono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
