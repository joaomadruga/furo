"use client";

import { useEffect, useRef, useState } from "react";
import styles from "@/app/landing.module.css";
import { Onboarding } from "@/components/onboarding";
import { Stage } from "@/components/stage";
import { credits, landing, LOCALE, PATH, photos } from "@/lib/landing";
import { LETTER_O } from "@/lib/peek";
import { feel, stage } from "@/lib/stage";
import type { Language } from "@/lib/texts";

/** The logo without its last letter: the o is the shape that <Stage> moves around the page. */
const Name = () => (
  <span className={styles.name}>
    <svg viewBox="-2 -84.5 362.3 131" aria-hidden="true"><path d="M130.84 -58.01C137.82 -58.51 142.86 -63.09 142.86 -70.27C142.86 -77.20 138.43 -81.62 131.64 -82.35C129.46 -82.58 127.20 -82.51 125.07 -81.99C119.34 -80.59 115.91 -76.04 115.91 -70.19C115.92 -61.56 122.85 -57.42 130.84 -58.01ZM37.36 32.76C35.09 32.34 34.07 31.41 33.66 29.13C33.47 28.02 33.42 26.89 33.42 25.76L33.42 -10.81C33.42 -23.25 40.59 -32.31 53.59 -31.70C57.41 -31.53 61.15 -30.48 63.33 -27.11C65.84 -23.23 66.07 -17.07 66.07 -12.60L66.07 26.29C66.07 30.21 65.75 32.44 61.47 33.11L55.51 34.05L55.51 41.00L98.50 41.00L98.50 33.91L91.82 32.94C87.41 32.30 86.85 30.46 86.85 26.26L86.85 -15.98C86.85 -23.04 85.44 -30.55 80.73 -36.06C76.11 -41.46 69.39 -43.61 62.47 -43.95C56.98 -44.22 51.48 -43.36 46.48 -40.98C41.58 -38.64 37.39 -35.01 34.39 -30.48C33.77 -29.55 33.21 -28.59 32.69 -27.60C32.52 -27.26 32.43 -26.86 32.18 -26.58C32.09 -26.48 31.78 -26.45 31.77 -26.58L31.05 -41.65C31.01 -42.36 29.97 -42.88 29.25 -42.83L0.86 -41.03L0.00 -33.68L7.09 -32.78C10.41 -32.36 11.80 -31.40 12.33 -28.05C12.60 -26.38 12.64 -24.69 12.64 -23.00L12.64 25.07C12.64 26.26 12.61 27.45 12.44 28.62C12.08 31.21 11.12 32.33 8.48 32.76L1.44 33.91L1.44 41.00L44.42 41.00L44.42 34.05ZM201.80 32.76C199.52 32.34 198.50 31.41 198.10 29.13C197.90 28.02 197.86 26.89 197.86 25.76L197.86 -10.81C197.86 -23.25 205.02 -32.31 218.02 -31.70C221.84 -31.53 225.58 -30.48 227.76 -27.11C230.27 -23.23 230.50 -17.07 230.50 -12.60L230.50 26.29C230.50 30.21 230.19 32.44 225.90 33.11L219.94 34.05L219.94 41.00L262.93 41.00L262.93 33.91L256.25 32.94C251.84 32.30 251.28 30.46 251.28 26.26L251.28 -15.98C251.28 -23.04 249.87 -30.55 245.16 -36.06C240.54 -41.46 233.82 -43.61 226.91 -43.95C221.41 -44.22 215.91 -43.36 210.92 -40.98C206.01 -38.64 201.82 -35.01 198.82 -30.48C198.21 -29.55 197.64 -28.59 197.12 -27.60C196.95 -27.26 196.87 -26.86 196.61 -26.58C196.52 -26.48 196.21 -26.45 196.21 -26.58L195.48 -41.65C195.44 -42.36 194.40 -42.88 193.69 -42.83L165.30 -41.03L164.43 -33.68L171.52 -32.78C174.84 -32.36 176.24 -31.40 176.76 -28.05C177.03 -26.38 177.07 -24.69 177.07 -23.00L177.07 25.07C177.07 26.26 177.04 27.45 176.87 28.62C176.51 31.21 175.55 32.33 172.91 32.76L165.87 33.91L165.87 41.00L208.85 41.00L208.85 34.05ZM146.62 32.56C144.11 32.15 142.79 31.32 142.26 28.77C142.02 27.58 141.96 26.35 141.96 25.14L141.96 -41.49C141.96 -42.20 140.82 -42.56 140.12 -42.52L109.25 -40.95L108.44 -33.44L115.45 -32.55C118.86 -32.11 120.29 -31.12 120.84 -27.67C121.11 -25.97 121.16 -24.24 121.16 -22.52L121.16 24.68C121.16 26.01 121.12 27.35 120.90 28.67C120.46 31.33 119.25 32.23 116.61 32.60L108.60 33.75L108.60 41.00L154.65 41.00L154.65 33.90Z" /><path className={styles.still} transform="translate(313.99 0)" fillRule="evenodd" d={LETTER_O} /></svg>
    <span data-anchor />
  </span>
);

/** The page in both languages. Changing it swaps the words in place: the number, the answer and Peek stay where they are. */
export function Landing({ initial }: { initial: Language }) {
  const [language, setLanguage] = useState(initial), [swapping, setSwapping] = useState(false), [swapped, setSwapped] = useState(false);
  const t = landing[language], other: Language = language === "en" ? "pt" : "en", timer = useRef(0);

  useEffect(() => { document.documentElement.lang = LOCALE[language]; document.title = landing[language].title; }, [language]);
  useEffect(() => () => clearTimeout(timer.current), []);
  function change() {
    if (swapping) return;
    setSwapping(true); feel("happy", 900); stage.push = .5;
    timer.current = window.setTimeout(() => {
      setLanguage(other); setSwapped(true); setSwapping(false);
      history.replaceState(history.state, "", PATH[other] + location.search);
    }, 170);
  }

  return (
    <main className={styles.landing} lang={LOCALE[language]} data-stage data-at="intro" data-story="0" data-check="message" data-swapping={swapping || undefined} data-swapped={swapped || undefined}>
      <Stage photos={photos} />
      <div className={styles.intro} data-intro aria-hidden="true"><Name /></div>

      <header className={styles.bar}>
        <a href="#start"><img src="/logo.svg" alt="nino" width={362} height={131} /></a>
        <nav>
          <button type="button" className={styles.language} lang={LOCALE[other]} onClick={change}>{t.other}</button>
          <a className={styles.jump} href="#start">{t.start}</a>
        </nav>
      </header>

      <section id="start" className={styles.hero} data-scene="hero"><Onboarding language={language} settled={swapped} /></section>

      <section className={styles.news} data-scene="news" aria-labelledby="news">
        <div className={styles.pinned}>
          <div className={styles.words}>
            <h2 id="news">{t.news}</h2>
            <ul>
              {t.stories.map((s, i) => (
                <li key={i} data-i={i}>
                  <p>“{s.said}”</p>
                  <h3><a href={s.source.url} target="_blank" rel="noopener">{s.headline}</a></h3>
                  <span>{s.source.name}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className={styles.object} data-anchor />
        </div>
      </section>

      <section className={styles.check} data-scene="check" aria-labelledby="check">
        <div className={styles.pinned}>
          <div className={styles.words}>
            <h2 id="check">{t.check}</h2>
            <div className={styles.claim}>
              <blockquote>{t.claim}</blockquote>
              <div className={styles.verdict}>
                <h3><i />{t.verdict}</h3>
                <p>{t.why}</p>
                <p>{t.proof.map((l) => <a key={l.url} href={l.url} target="_blank" rel="noopener">{l.name}</a>)}</p>
              </div>
            </div>
          </div>
          <div className={styles.object} data-anchor />
        </div>
      </section>

      <section className={styles.end} data-scene="end" aria-labelledby="end">
        <h2 id="end">{t.end}</h2>
        <a className={styles.main} href="#start">{t.start}</a>
        <Name />
        <footer>
          {t.examples} {t.credit}{" "}
          {credits.map((c, i) => (
            <span key={c.by}>{i > 0 && ", "}<a href={c.url} target="_blank" rel="noopener">{c.by}</a>{c.license && <> (<a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener">{c.license}</a>, {t.cropped})</>}</span>
          ))}
        </footer>
      </section>
    </main>
  );
}
