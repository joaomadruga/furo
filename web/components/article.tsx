import { Fragment, type ReactNode } from "react";
import type { Photo } from "@/lib/types";

/** The article comes as blocks of plain text. Only two marks exist: **bold**, and "- " at the start of a bullet. */
function bold(text: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}

export function Figure({ photo, credit, first = false }: { photo: Photo; credit: string; first?: boolean }) {
  return (
    <figure className={photo.height > photo.width ? "tall" : undefined}>
      <img src={photo.src} alt={photo.alt} width={photo.width} height={photo.height} loading={first ? "eager" : "lazy"} fetchPriority={first ? "high" : undefined} />
      <figcaption>{credit}: {photo.credit}</figcaption>
    </figure>
  );
}

export function Article({ blocks, headings, photos, credit, game, gameAt }: { blocks: string[]; headings?: (string | null)[] | null; photos: Photo[]; credit: string; game: ReactNode; gameAt: number }) {
  const out: ReactNode[] = [];
  let bullets: ReactNode[] = [];
  const flush = () => {
    if (bullets.length) out.push(<ul key={`list-${out.length}`}>{bullets}</ul>);
    bullets = [];
  };
  blocks.forEach((block, i) => {
    if (i === gameAt) {
      flush();
      out.push(<Fragment key="game">{game}</Fragment>);
    }
    const heading = headings?.[i];
    if (heading) {
      flush();
      out.push(<h2 key={`heading-${i}`}>{heading}</h2>);
    }
    if (block.startsWith("- ")) bullets.push(<li key={i}>{bold(block.slice(2))}</li>);
    else {
      flush();
      out.push(<p key={i}>{bold(block)}</p>);
    }
    const here = photos.filter((p) => p.at === i);
    if (here.length) flush();
    here.forEach((p) => out.push(<Figure key={p.src} photo={p} credit={credit} />));
  });
  flush();
  if (gameAt >= blocks.length) out.push(<Fragment key="game">{game}</Fragment>);
  return <>{out}</>;
}
