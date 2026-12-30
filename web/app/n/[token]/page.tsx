import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Fragment } from "react";
import { Feedback } from "@/components/feedback";
import { Quiz } from "@/components/quiz";
import { Tracker } from "@/components/tracker";
import { getStory } from "@/lib/api";
import { texts } from "@/lib/texts";

type Props = { params: Promise<{ token: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const story = await getStory((await params).token);
  return story ? { title: `${story.headline} | furo`, description: story.summary } : {};
}

function formatDay(day: string, locale: string): string {
  const d = new Date(`${day}T12:00:00Z`);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString(locale, { day: "numeric", month: "long", timeZone: "UTC" });
}

export default async function StoryPage({ params }: Props) {
  const { token } = await params;
  const story = await getStory(token);
  if (!story) notFound();
  const t = texts(story.language);
  const question = encodeURIComponent(`${t.tellMeMore}: ${story.headline}`);
  const listen = encodeURIComponent(`${t.listenRequest}: ${token}`);
  return (
    <main className="page" lang={t.locale}>
      <Tracker token={token} words={story.article.join(" ").split(/\s+/).length} />
      <header className="top">
        <img src="/logo.svg" alt="furo" width={112} height={49} />
        <time dateTime={story.day}>{formatDay(story.day, t.locale)}</time>
      </header>
      <article id="article">
        <h1>{story.headline}</h1>
        <p className="lead">{story.summary}</p>
        <div className="body">
          {story.article.map((p, i) => {
            const heading = story.section_headings?.[i];
            return (
              <Fragment key={i}>
                {heading && <h2>{heading}</h2>}
                <p>{p}</p>
              </Fragment>
            );
          })}
          <p className="source">
            <a href={story.url} target="_blank" rel="noopener noreferrer" data-track="source">
              {t.readOriginal} · {story.outlet}
            </a>
          </p>
        </div>
      </article>
      {story.quiz && <Quiz token={token} quiz={story.quiz} language={story.language} />}
      <Feedback token={token} initial={story.feedback} language={story.language} />
      {story.whatsapp && (
        <>
          <a className="talk" href={`https://wa.me/${story.whatsapp}?text=${listen}`} data-track="back">
            {t.listen}
          </a>
          <a className="talk" href={`https://wa.me/${story.whatsapp}?text=${question}`} data-track="back">
            {t.talk}
          </a>
        </>
      )}
      <nav aria-label={t.more}>
        {story.others.map((o) => (
          <Link key={o.token} href={`/n/${o.token}`} prefetch={false}>{o.headline}</Link>
        ))}
        <Link className="play" href={`/desafio/${token}`} prefetch={false}>{t.play}</Link>
      </nav>
      <footer>{t.footer}</footer>
    </main>
  );
}
