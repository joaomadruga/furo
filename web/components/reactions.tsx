"use client";

import { useEffect, useRef, useState } from "react";
import { burst, buzz } from "@/lib/burst";
import { post } from "@/lib/post";
import { texts, type Language } from "@/lib/texts";
import type { FeedbackValue } from "@/lib/types";

const THUMB = "M7 10.5v9.2c0 .7-.6 1.3-1.3 1.3H3.8c-.7 0-1.3-.6-1.3-1.3v-7.9c0-.7.6-1.3 1.3-1.3H7Zm2 9.3V10.9l3.9-7.6c.2-.4.6-.6 1-.6 1.4 0 2.5 1.2 2.4 2.6L16 9h3.7c1.5 0 2.6 1.4 2.3 2.8l-1.5 7c-.3 1.3-1.4 2.2-2.7 2.2h-6.2c-1 0-1.9-.4-2.6-1.2Z";
const svg = (down: boolean) => `<svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true"${down ? ' style="transform:rotate(180deg)"' : ""}><path d="${THUMB}"/></svg>`;

function Thumb({ down = false }: { down?: boolean }) {
  return <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true" className={down ? "down" : undefined}><path d={THUMB} /></svg>;
}

/** Floats over the story, within reach of the thumb. One tap teaches nino; tapping again undoes it. */
export function Reactions({ token, initial, language }: { token: string; initial: FeedbackValue; language: Language }) {
  const t = texts(language);
  const [value, setValue] = useState<FeedbackValue>(initial);
  const [note, setNote] = useState("");
  const [shown, setShown] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    const look = () => window.scrollY > 160 && setShown(true); // first the headline, then the opinion
    look();
    window.addEventListener("scroll", look, { passive: true });
    return () => {
      window.removeEventListener("scroll", look);
      clearTimeout(timer.current);
    };
  }, []);

  async function choose(v: "more" | "less", from: HTMLElement) {
    const before = value;
    const next = value === v ? null : v;
    setValue(next);
    buzz(10);
    if (next)
      burst(from, 7, () => {
        const el = document.createElement("span");
        el.innerHTML = svg(v === "less");
        return el;
      }, v === "more" ? { up: 190, spread: 60, fall: -40 } : { up: 40, spread: 50, fall: 130 });
    const ok = await post(token, "feedback", { value: next });
    if (!ok) setValue(before);
    setNote(!ok ? t.retry : next === "more" ? t.notedMore : next === "less" ? t.notedLess : t.undone);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setNote(""), 2600);
  }

  return (
    <div className="float" data-shown={shown} role="group" aria-label={t.about}>
      <p role="status" data-shown={!!note}>{note}</p>
      <div>
        <button aria-label={t.moreOfThis} aria-pressed={value === "more"} onClick={(e) => choose("more", e.currentTarget)}><Thumb /></button>
        <button aria-label={t.lessOfThis} aria-pressed={value === "less"} onClick={(e) => choose("less", e.currentTarget)}><Thumb down /></button>
      </div>
    </div>
  );
}
