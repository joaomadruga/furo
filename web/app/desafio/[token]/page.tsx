import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Challenge } from "@/components/challenge";
import { getStory } from "@/lib/api";
import { texts } from "@/lib/texts";

type Props = { params: Promise<{ token: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const story = await getStory((await params).token);
  return story ? { title: `${texts(story.language).fake} | nino` } : {};
}

export default async function ChallengePage({ params }: Props) {
  const { token } = await params;
  const story = await getStory(token);
  if (!story) notFound();
  const t = texts(story.language);
  return (
    <main className="page" lang={t.locale}>
      <header className="top">
        <img src="/logo.svg" alt="nino" width={112} height={40} />
      </header>
      <h1>{t.fake}</h1>
      <Challenge token={token} language={story.language} />
      <nav aria-label={t.back}>
        <Link href={`/n/${token}`} prefetch={false}>{t.back}</Link>
      </nav>
    </main>
  );
}
