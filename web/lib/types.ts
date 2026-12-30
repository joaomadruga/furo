import type { Language } from "./texts";

export type QuizResult = { choice: number; correct: boolean; correct_index: number; streak?: Streak };
export type DayState = "done" | "missed" | "free" | "open";
export type Streak = { days: number; best: number; today: boolean; week: DayState[] };
export type Photo = { src: string; width: number; height: number; alt: string; credit: string; at: number };
export type Score = { right: number; played: number };
export type Quiz = { at: number; before: string; after: string; options: string[]; result: QuizResult | null };
export type FeedbackValue = "more" | "less" | null;

export type Story = {
  headline: string;
  summary: string;
  article: string[];
  section_headings?: (string | null)[] | null;
  photos: Photo[];
  tones: string[] | null;
  streak: Streak;
  outlet: string;
  url: string;
  also: { outlet: string; url: string }[];
  day: string;
  topic: string;
  feedback: FeedbackValue;
  language: Language;
  whatsapp: string;
  quiz: Quiz | null;
};

export type ChallengeItem = { headline: string; context: string; outlet: string; url: string; fake: boolean };
export type Challenge =
  | { status: "making" | "unavailable" }
  | {
      status: "ready";
      headlines: string[];
      result: { choice: number; correct: boolean; correct_index: number; score: Score; items: ChallengeItem[] } | null;
    };
