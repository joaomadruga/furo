"use client";

import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import styles from "@/app/landing.module.css";
import { listen, type Recording } from "@/lib/microphone";
import { landing, type Problem } from "@/lib/landing";
import { feel, stage, type Step } from "@/lib/stage";
import type { Language } from "@/lib/texts";

const digits = (s: string) => s.replace(/\D/g, "").replace(/^55(?=\d{10,})/, "").replace(/^0/, "").slice(0, 11);
const isMobile = (d: string) => /^[1-9]{2}9\d{8}$/.test(d);
const pretty = (d: string) => (d.length < 3 ? d : `(${d.slice(0, 2)}) ${d.length < 8 ? d.slice(2) : `${d.slice(2, 7)}-${d.slice(7)}`}`);
/** Without a country code the number is Brazilian. With one, it can be from anywhere. */
const abroad = (s: string) => s.trim().startsWith("+");
const complete = (s: string) => { const d = s.replace(/\D/g, ""); return abroad(s) && !d.startsWith("55") ? /^[1-9]\d{7,14}$/.test(d) : isMobile(digits(s)); };
const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const LONGEST = 60;

type Saved = { status: "saved" | "closed"; chat?: Record<Language, string>; canInvite?: boolean };
class Refused extends Error { constructor(readonly status: number) { super(); } }
async function post<T>(url: string, body: BodyInit): Promise<T> {
  const r = await fetch(url, { method: "POST", body });
  if (!r.ok) throw new Refused(r.status);
  return r.json();
}

/** `settled`: the words have already made their entrance. */
export function Onboarding({ language, settled }: { language: Language; settled: boolean }) {
  const t = landing[language];
  const [step, setStep] = useState<Step>("phone");
  const [phone, setPhone] = useState("");
  const [about, setAbout] = useState("");
  const [error, setError] = useState<Problem | "">("");
  const [seconds, setSeconds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [invited, setInvited] = useState<"" | "calling" | "sent" | "failed">("");
  const recording = useRef<Recording | null>(null), root = useRef<HTMLDivElement>(null), first = useRef(true);

  function go(next: Step, problem: Problem | "" = "") {
    stage.step = next; stage.watching = null;
    setError(problem); setStep(next);
    if (problem) { stage.shake = 1; feel("tight", 700); }
  }
  function wrong(problem: Problem) { setError(problem); stage.shake = 1; feel("tight", 700); }

  useEffect(() => {
    if (first.current) { first.current = false; return; }
    root.current?.querySelector<HTMLElement>(`[data-step~="${step}"] [data-focus]`)?.focus({ preventScroll: true });
  }, [step]);
  useEffect(() => () => recording.current?.cancel(), []);
  useEffect(() => {
    if (step !== "recording") return;
    const began = Date.now(), id = setInterval(() => { const s = Math.floor((Date.now() - began) / 1000); setSeconds(s); if (s >= LONGEST) void finish(); }, 250);
    return () => clearInterval(id);
  }, [step]);

  function type(value: string) {
    const before = digits(phone).length, d = digits(value);
    setPhone(abroad(value) ? value.replace(/[^\d+ ()-]/g, "") : d.length < before || (language === "en" && !isMobile(d)) ? value : pretty(d)); setError("");
    stage.sun = d.length / 11;
    if (d.length > before) stage.push = d.length === 11 ? .55 : .2;
    if (complete(value)) feel("happy", 1100);
  }
  function leavePhone(e: FormEvent) {
    e.preventDefault();
    if (!complete(phone)) return wrong("number");
    stage.sun = 1; go("talk");
    setTimeout(() => { stage.push = 1; }, 240); // the number has just reached Peek
  }

  async function speak() {
    if (busy) return;
    setBusy(true); setSeconds(0);
    try {
      recording.current = await listen((level) => { stage.level = level; });
      go("recording");
    } catch {
      go("write", "microphone");
    }
    setBusy(false);
  }
  async function finish() {
    const r = recording.current;
    if (!r) return;
    recording.current = null;
    const audio = await r.stop();
    stage.level = 0;
    if (!audio) return go("talk", "silence");
    go("thinking");
    try {
      const { text } = await post<{ text: string }>(`/api/voice?language=${language}`, audio);
      if (!text) return go("talk", "unclear");
      setAbout(text); go("review"); feel("happy", 1600);
    } catch (ex) {
      go("write", ex instanceof Refused && ex.status === 429 ? "tooMany" : "lost");
    }
  }
  async function save() {
    if (busy) return;
    if (about.trim().length < 2) return wrong("empty");
    setBusy(true); setError("");
    try {
      setSaved(await post<Saved>("/api/leads", JSON.stringify({ phone, about, language })));
      go("done"); stage.push = 1;
    } catch (ex) {
      const status = ex instanceof Refused ? ex.status : 0;
      wrong(status === 429 ? "wait" : "unsaved");
    }
    setBusy(false);
  }
  async function invite() {
    setInvited("calling");
    try {
      const { status } = await post<{ status: string }>("/api/signup", JSON.stringify({ phone }));
      setInvited(status === "sent" ? "sent" : "failed");
    } catch { setInvited("failed"); }
  }

  const on = (...names: Step[]) => ({ className: styles.step, "data-step": names.join(" "), "data-on": names.includes(step) || undefined, inert: !names.includes(step) });
  const problem = <p role="alert" className={styles.error}>{error && t.problems[error]}</p>, hearing = step === "recording";
  return (
    <div ref={root} className={styles.form} data-now={step}>
      <div className={styles.anchor} data-anchor>
        {(step === "talk" || hearing) && <button type="button" className={styles.touch} tabIndex={-1} aria-hidden="true" onClick={hearing ? finish : speak} />}
      </div>
      <div className={styles.steps}>
        <form {...on("phone")} onSubmit={leavePhone} noValidate>
          <h1>{t.headline.split(" ").map((w, i) => <span key={i} style={settled ? { animation: "none" } : { animationDelay: `${1500 + i * 35}ms` }}>{w} </span>)}</h1>
          <p className={styles.sub}>{t.sub}</p>
          <div className={styles.field}>
            <input id="phone" type="tel" inputMode="tel" autoComplete={language === "pt" ? "tel-national" : "tel"} aria-label={t.phone} placeholder={t.example} maxLength={24} data-focus
              value={phone} onChange={(e) => type(e.target.value)} onFocus={(e) => { stage.watching = e.target; }} onBlur={() => { stage.watching = null; }} aria-invalid={!!error && step === "phone"} />
            <button>{t.start}</button>
          </div>
          {step === "phone" && problem}
          <p className={styles.note}>{t.consent}</p>
        </form>

        <div {...on("talk", "recording")}>
          <div className={styles.swap}>
            <h2 data-on={!hearing || undefined}>{t.ask}</h2>
            <h2 data-on={hearing || undefined} aria-hidden={!hearing}>{t.listening}</h2>
          </div>
          <p className={styles.sub}>{t.ideas}</p>
          <button type="button" className={styles.main} onClick={hearing ? finish : speak} disabled={busy} data-focus>
            {hearing ? <><i className={styles.stop} />{t.stop}<time>{clock(seconds)}</time></> : <><Mic />{t.speak}</>}
          </button>
          <button type="button" className={styles.quiet} style={{ visibility: hearing ? "hidden" : undefined }} onClick={() => go("write")}>{t.preferWriting}</button>
          {step === "talk" && problem}
          <p className={styles.note}>{t.privacy}</p>
        </div>

        <div {...on("thinking")}><h2 role="status">{step === "thinking" ? t.thinking : ""}</h2></div>

        <div {...on("review")}>
          <p className={styles.sub}>{t.heard}</p>
          {step === "review" && <Transcript text={about} />}
          <div className={styles.row}>
            <button type="button" className={styles.main} onClick={save} disabled={busy} data-focus>{busy ? t.saving : t.yes}</button>
            <button type="button" className={styles.quiet} onClick={() => go("write")}>{t.fix}</button>
            <button type="button" className={styles.quiet} onClick={() => go("talk")}>{t.again}</button>
          </div>
          {step === "review" && problem}
        </div>

        <form {...on("write")} onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <h2><label htmlFor="about">{t.write}</label></h2>
          <textarea id="about" rows={3} maxLength={3000} placeholder={t.topics} value={about} data-focus
            onChange={(e) => { setAbout(e.target.value); setError(""); }} onFocus={(e) => { stage.watching = e.target; }} onBlur={() => { stage.watching = null; }} />
          <div className={styles.row}>
            <button className={styles.main} disabled={busy}>{busy ? t.saving : t.yes}</button>
            <button type="button" className={styles.quiet} onClick={() => go("talk")}>{t.preferTalking}</button>
          </div>
          {step === "write" && problem}
        </form>

        <div {...on("done")}>
          {saved?.status === "closed" ? (
            <><h2>{t.closed}</h2><p className={styles.sub}>{t.closedWhy}</p></>
          ) : (
            <>
              <h2>{t.done}</h2>
              <p className={styles.sub}>{t.ready}</p>
              <a className={styles.main} href={saved?.chat?.[language]} target="_blank" rel="noopener" data-focus>{t.open}</a>
              {saved?.canInvite && (invited ? <p role="status" className={styles.quiet}>{t.invite[invited]}</p> : <button type="button" className={styles.quiet} onClick={invite}>{t.callMe}</button>)}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

const Mic = () => <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><rect x="8.5" y="2.5" width="7" height="12" rx="3.5" fill="currentColor" stroke="none" /><path d="M5 11.5a7 7 0 0 0 14 0M12 18.5v3" /></svg>;

/** The words leave Peek one by one and land in their place. */
function Transcript({ text }: { text: string }) {
  const box = useRef<HTMLParagraphElement>(null), words = text.split(/\s+/);
  useLayoutEffect(() => {
    const from = box.current!.closest("[data-now]")!.querySelector("[data-anchor]")!.getBoundingClientRect(), gap = Math.min(55, 1500 / words.length);
    const spans = [...box.current!.children] as HTMLElement[], places = spans.map((el) => el.getBoundingClientRect());
    spans.forEach((el, i) => {
      el.style.setProperty("--x", `${from.left + from.width / 2 - places[i].left - places[i].width / 2}px`);
      el.style.setProperty("--y", `${from.top + from.height / 2 - places[i].top - places[i].height / 2}px`);
      el.style.animationDelay = `${220 + i * gap}ms`;
      el.dataset.fly = "";
    });
  }, [text]);
  return <p ref={box} className={styles.heard} data-long={text.length > 140 || undefined} tabIndex={text.length > 300 ? 0 : undefined}>{words.map((w, i) => <span key={i}>{w} </span>)}</p>;
}
