export type Language = "en" | "pt";

/** The pages follow the language of the story, which is the one the reader chose on WhatsApp. */
const TEXTS = {
  en: {
    locale: "en-US", retry: "That was not saved. Try again.",
    readOriginal: "Read the original story", otherSources: "Other sources", listen: "listen on whatsapp", listenRequest: "listen", tellMeMore: "Tell me more about", talk: "Talk about it on WhatsApp",
    gap: "Fill the gap", missing: "missing words", right: "Spot on.", wrong: (a: string) => `It was not “${a}”. It counts anyway.`,
    promise: "Right or wrong, it punches today.", promiseDone: "Today is already punched. This one is for fun.",
    streakDays: (n: number) => (n ? `${n}-day streak` : "Start your streak"), inARow: (n: number) => (n === 1 ? "day in a row" : "days in a row"), week: "Your last seven days",
    dayState: { done: "answered", missed: "missed", free: "no game that day", open: "today, still open" },
    punched: "Today is punched. Come back tomorrow for the next one.", record: "Your longest streak so far.", alreadyPunched: "Today was already punched.", photo: "Photo",
    score: (r: number, p: number) => `Your score: ${r} of ${p}.`,
    about: "What you think of the subject", moreOfThis: "More of this", lessOfThis: "Less of this", notedMore: "More of this next time.", notedLess: "Less of this next time.", undone: "Undone.",
    fake: "Spot the fake", back: "Back to the story", making: "Making today's game. It takes a minute or two.", unavailable: "No game today: not enough stories passed the check.",
    howTo: "Two are true, one is not. Tap the lie.", caught: "You caught the lie.", wasTrue: (l: string) => `That one was true. ${l} was the fake.`, isFake: "Fake.", isTrue: "True.",
  },
  pt: {
    locale: "pt-BR", retry: "Não consegui registrar. Tente de novo.",
    readOriginal: "Ler a reportagem original", otherSources: "Outras fontes", listen: "ouvir no whatsapp", listenRequest: "ouvir", tellMeMore: "Me conta mais sobre", talk: "Conversar sobre isso no WhatsApp",
    gap: "Manchete furada", missing: "palavra que falta", right: "Na mosca.", wrong: (a: string) => `Não era “${a}”. Mas vale do mesmo jeito.`,
    promise: "Acertando ou errando, fura o dia de hoje.", promiseDone: "O dia de hoje já está furado. Esta é por esporte.",
    streakDays: (n: number) => (n ? `${n} ${n === 1 ? "dia" : "dias"} de streak` : "Comece sua streak"), inARow: (n: number) => (n === 1 ? "dia seguido" : "dias seguidos"), week: "Seus últimos sete dias",
    dayState: { done: "respondido", missed: "perdido", free: "dia sem jogo", open: "hoje, ainda aberto" },
    punched: "Dia furado. Amanhã tem mais.", record: "Sua maior streak até agora.", alreadyPunched: "O dia de hoje já estava furado.", photo: "Foto",
    score: (r: number, p: number) => `Seu placar: ${r} de ${p}.`,
    about: "O que achou do assunto", moreOfThis: "Quero mais disso", lessOfThis: "Menos disso", notedMore: "Mais disso nas próximas.", notedLess: "Menos disso nas próximas.", undone: "Desfeito.",
    fake: "Qual é a falsa?", back: "Voltar para a notícia", making: "Estou montando o jogo de hoje. Leva um ou dois minutos.", unavailable: "O jogo de hoje não saiu: faltou notícia que passasse na checagem.",
    howTo: "Duas são verdade, uma não. Toque na mentira.", caught: "Você pegou a mentira.", wasTrue: (l: string) => `Essa era verdade. A falsa era a ${l}.`, isFake: "Falsa.", isTrue: "Verdade.",
  },
};

export const texts = (language: Language) => TEXTS[language] ?? TEXTS.en;
