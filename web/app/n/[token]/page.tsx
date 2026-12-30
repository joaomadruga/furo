import type { Metadata, Viewport } from "next";
import { notFound } from "next/navigation";
import { Article, Figure } from "@/components/article";
import { Quiz } from "@/components/quiz";
import { Reactions } from "@/components/reactions";
import { StreakBadge } from "@/components/streak";
import { Tracker } from "@/components/tracker";
import { getStory } from "@/lib/api";
import { texts } from "@/lib/texts";

type Props = { params: Promise<{ token: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const story = await getStory((await params).token);
  return story ? { title: `${story.headline} | nino`, description: story.summary } : {};
}

/** The browser's own bar takes the light of the picture too. */
export async function generateViewport({ params }: Props): Promise<Viewport> {
  const story = await getStory((await params).token);
  return { themeColor: story?.tones?.[0] ?? "#A9D2FF" };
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
  const main = story.photos.find((p) => p.at === 0);
  const question = encodeURIComponent(`${t.tellMeMore}: ${story.headline}`);
  const listen = encodeURIComponent(`${t.listenRequest}: ${token}`);
  return (
    <main className="page" lang={t.locale}>
      {story.tones && <style>{`:root{${story.tones.map((c, i) => `--tone-${i}:${c}`).join(";")}}`}</style>}
      <Tracker token={token} words={story.article.join(" ").split(/\s+/).length} />
      <header className="top">
        <img src="/logo.svg" alt="nino" width={112} height={40} />
        <StreakBadge initial={story.streak} language={story.language} />
      </header>
      <article id="article">
        <time dateTime={story.day}>{formatDay(story.day, t.locale)}</time>
        <h1>{story.headline}</h1>
        <p className="lead">{story.summary}</p>
        {main && <Figure photo={main} credit={t.photo} first />}
        <div className="body">
          <Article blocks={story.article} headings={story.section_headings} photos={story.photos.filter((p) => p !== main)} credit={t.photo} gameAt={story.quiz?.at ?? -1}
            game={story.quiz && <Quiz token={token} quiz={story.quiz} streak={story.streak} language={story.language} />} />
          <p className="source">
            <a href={story.url} target="_blank" rel="noopener noreferrer" data-track="source">
              {t.readOriginal} · {story.outlet}
            </a>
            {story.also.length > 0 && (
              <>
                <br />
                {t.otherSources}:{" "}
                {story.also.map((s, i) => (
                  <span key={s.url}>
                    {i > 0 && ", "}
                    <a href={s.url} target="_blank" rel="noopener noreferrer" data-track="source">{s.outlet}</a>
                  </span>
                ))}
              </>
            )}
          </p>
        </div>
      </article>
      <Reactions token={token} initial={story.feedback} language={story.language} />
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
    </main>
  );
}
