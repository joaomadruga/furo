"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { burst, buzz, calm, paper } from "@/lib/burst";
import { texts, type Language } from "@/lib/texts";
import type { Streak } from "@/lib/types";

const EVENT = "nino:streak";
export const announce = (s: Streak) => window.dispatchEvent(new CustomEvent<Streak>(EVENT, { detail: s }));

/** The count at the top of the page. */
export function StreakBadge({ initial, language }: { initial: Streak; language: Language }) {
  const t = texts(language);
  const [streak, setStreak] = useState(initial);
  useEffect(() => {
    const on = (e: Event) => setStreak((e as CustomEvent<Streak>).detail);
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  return (
    <p className="badge" data-today={streak.today}>
      <span className="dot" aria-hidden="true" />
      {t.streakDays(streak.days)}
    </p>
  );
}

/** The week as a punched card: light comes through each day that was answered. `fresh` plays the punch of today. */
export function PunchCard({ streak, fresh, grew, language }: { streak: Streak; fresh: boolean; grew: boolean; language: Language }) {
  const t = texts(language);
  const today = useRef<HTMLSpanElement>(null);
  const [days, setDays] = useState(fresh && grew ? streak.days - 1 : streak.days);
  const [punched, setPunched] = useState(!fresh || !grew);

  useEffect(() => {
    if (!fresh || !grew) return;
    const timer = setTimeout(() => {
      setPunched(true);
      setDays(streak.days);
      announce(streak);
      buzz([14, 50, 24]);
      if (today.current) burst(today.current, 16, paper);
    }, calm() ? 0 : 950);
    return () => clearTimeout(timer);
  }, [fresh, grew, streak]);

  const letters = Array.from({ length: 7 }, (_, i) =>
    new Date(Date.now() - (6 - i) * 86_400_000).toLocaleDateString(t.locale, { weekday: "narrow", timeZone: "America/Sao_Paulo" }));
  return (
    <div className="punch">
      <p className="count">
        <strong key={days} data-new={fresh && punched && grew}>{days}</strong>
        <span>{t.inARow(days)}</span>
      </p>
      <ol aria-label={t.week}>
        {streak.week.map((state, i) => {
          const last = i === 6;
          const shown = last && !punched ? "open" : state;
          return (
            <li key={i} style={{ "--i": i } as CSSProperties}>
              <span ref={last ? today : undefined} data-day={shown} data-new={last && fresh && grew && punched}
                role="img" aria-label={t.dayState[shown]} />
              <small aria-hidden="true">{letters[i]}</small>
            </li>
          );
        })}
      </ol>
      <p className="promise">{grew ? (streak.days > 1 && streak.days === streak.best ? t.record : t.punched) : t.alreadyPunched}</p>
    </div>
  );
}
