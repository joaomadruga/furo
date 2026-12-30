"use client";

import { useRef, useState } from "react";
import { PunchCard } from "@/components/streak";
import { burst, buzz, paper } from "@/lib/burst";
import { post } from "@/lib/post";
import { texts, type Language } from "@/lib/texts";
import type { Quiz as QuizData, QuizResult, Streak } from "@/lib/types";

export function Quiz({ token, quiz, streak: before, language }: { token: string; quiz: QuizData; streak: Streak; language: Language }) {
  const t = texts(language);
  const [result, setResult] = useState<QuizResult | null>(quiz.result);
  const [streak, setStreak] = useState(before);
  const [picked, setPicked] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [fresh, setFresh] = useState(false);
  const hole = useRef<HTMLSpanElement>(null);
  const grew = fresh && !before.today;

  async function play(choice: number) {
    if (picked !== null) return;
    setPicked(choice);
    setError("");
    buzz(8);
    const r = await post<QuizResult>(token, "quiz", { choice });
    if (!r) {
      setPicked(null);
      return setError(t.retry);
    }
    if (r.streak) setStreak(r.streak);
    setFresh(true);
    setResult(r);
    if (hole.current) burst(hole.current, 12, paper, { up: 60, spread: 80, fall: 110 });
  }

  return (
    <section className="quiz" aria-labelledby="quiz-title" data-done={!!result} data-fresh={fresh}>
      <h2 id="quiz-title">{t.gap}</h2>
      <p className="gap">
        {quiz.before}{" "}
        <span ref={hole} className="hole" data-open={!!result} data-busy={picked !== null && !result}>
          {result ? <span>{quiz.options[result.correct_index]}</span> : <span className="sr">{t.missing}</span>}
        </span>{" "}
        {quiz.after}
      </p>
      <div className="fold" data-open={!result} inert={!!result}>
        <div>
          <div className="options">
            {quiz.options.map((o, i) => (
              <button key={o} onClick={() => play(i)} disabled={picked !== null} data-picked={picked === i}>{o}</button>
            ))}
          </div>
          <p className="promise">{error || (before.today ? t.promiseDone : t.promise)}</p>
        </div>
      </div>
      <div className="fold" data-open={!!result}>
        <div role="status">
          {result && (
            <>
              <p className="verdict">{result.correct ? t.right : t.wrong(quiz.options[result.choice])}</p>
              <PunchCard streak={streak} fresh={fresh} grew={grew} language={language} />
            </>
          )}
        </div>
      </div>
    </section>
  );
}
