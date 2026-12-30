import type { Language } from "./texts";

export type QuizResult = { choice: number; correct: boolean; correct_index: number; score?: Score };
export type Score = { right: number; played: number };
export type Quiz = { before: string; after: string; options: string[]; result: QuizResult | null };
export type FeedbackValue = "more" | "less" | null;

export type Story = {
  headline: string;
  summary: string;
  article: string[];
  section_headings?: (string | null)[] | null;
  outlet: string;
  url: string;
  day: string;
  topic: string;
  feedback: FeedbackValue;
  language: Language;
  whatsapp: string;
  quiz: Quiz | null;
  others: { token: string; headline: string }[];
};

export type ChallengeItem = { headline: string; context: string; outlet: string; url: string; fake: boolean };
export type Challenge =
  | { status: "making" | "unavailable" }
  | {
      status: "ready";
      headlines: string[];
      result: { choice: number; correct: boolean; correct_index: number; score: Score; items: ChallengeItem[] } | null;
    };
