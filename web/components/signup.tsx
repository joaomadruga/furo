"use client";

import { useState, type FormEvent } from "react";
import styles from "@/app/landing.module.css";

type State = "idle" | "sending" | "sent" | "write" | "closed";
const digits = (s: string) => s.replace(/\D/g, "").replace(/^55(?=\d{11}$)/, "").replace(/^0/, "");
const isMobile = (d: string) => /^[1-9]{2}9\d{8}$/.test(d);
const pretty = (d: string) => `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;

const DONE = {
  sent: ["Pronto. Olhe seu WhatsApp.", "Mandei uma mensagem para você. Se ela não chegar, me chame."],
  write: ["Falta só um oi.", "O WhatsApp pede que a primeira mensagem seja sua. Toque no botão e envie."],
  closed: ["Ainda estou em teste.", "Por enquanto só falo com os números da lista. Volte daqui a pouco."],
} as const;

export function Signup({ chat }: { chat: string }) {
  const [phone, setPhone] = useState("");
  const [state, setState] = useState<State>("idle");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (state === "sending") return;
    if (!isMobile(digits(phone))) return setError("Confira o número: DDD e os 9 dígitos do celular.");
    setError("");
    setState("sending");
    try {
      const r = await fetch("/api/signup", { method: "POST", body: JSON.stringify({ phone }) });
      if (r.ok) return setState((await r.json()).status);
      setError(r.status === 422 ? "Confira o número: DDD e os 9 dígitos do celular." : r.status === 429 ? "Muitas tentativas. Espere uma hora e tente de novo." : "Não consegui enviar. Tente de novo.");
    } catch {
      setError("Não consegui enviar. Tente de novo.");
    }
    setState("idle");
  }

  const done = state !== "idle" && state !== "sending" ? DONE[state] : null;
  return (
    <>
      <img className={styles.peek} src={done ? "/peek-correct.svg" : "/peek-hello.svg"} alt="" width={400} height={418} />
      <div role="status" className={styles.done}>
        {done && (
          <>
            <h1>{done[0]}</h1>
            <p>{done[1]}</p>
          </>
        )}
      </div>
      {done && state !== "closed" && <a className={state === "write" ? styles.chat : undefined} href={chat}>Chamar o nino no WhatsApp</a>}
      {!done && (
        <form onSubmit={submit} noValidate>
          <h1><label htmlFor="phone">Deixe seu número de celular e faremos o resto</label></h1>
          <div className={styles.field}>
            <input id="phone" type="tel" inputMode="tel" autoComplete="tel-national" placeholder="(11) 99999-0000" maxLength={24}
              value={phone} onChange={(e) => { setPhone(e.target.value); setError(""); }}
              onBlur={() => isMobile(digits(phone)) && setPhone(pretty(digits(phone)))}
              aria-invalid={!!error} aria-describedby="note error" />
            <button disabled={state === "sending"}>{state === "sending" ? "Enviando…" : "Receber notícias"}</button>
          </div>
          <p id="error" role="alert" className={styles.error}>{error}</p>
          <p id="note" className={styles.note}>O nino leva as suas notícias até o WhatsApp, todo dia de manhã. Ao enviar, você aceita receber as mensagens.</p>
        </form>
      )}
    </>
  );
}
