import type { Look } from "./peek";

export type Step = "phone" | "talk" | "recording" | "thinking" | "review" | "write" | "done";

/** What the form tells the animation. Plain values, read once per frame: nothing here makes React render. */
export const stage = {
  step: "phone" as Step,
  /** How loud the voice is now, 0 to 1. */ level: 0,
  /** How much of the number is typed, 0 to 1. The sun rises with it. */ sun: 0,
  /** An element Peek should look at, such as the field in use. */ watching: null as Element | null,
  mood: null as { look: Look; until: number } | null,
  /** A push: 1 is a gulp, small values are a nod. */ push: 0,
  shake: 0,
  /** Centre of the shape on the screen. */ x: 0, y: 0,
};
export const feel = (look: Look, ms = 900) => { stage.mood = { look, until: performance.now() + ms }; };
