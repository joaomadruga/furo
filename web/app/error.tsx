"use client";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="message" lang="pt-BR">
      <img src="/peek-wrong.svg" alt="" width={120} height={126} />
      <h1>A notícia não abriu</h1>
      <p>O nino não respondeu a tempo.</p>
      <button className="pill" onClick={() => { reset(); location.reload(); }}>Tentar de novo</button>
    </main>
  );
}
