export type Language = "en" | "pt";

/** The pages follow the language of the story, which is the one the reader chose on WhatsApp. */
const TEXTS = {
  en: {
    locale: "en-US", retry: "That was not saved. Try again.",
    readOriginal: "Read the original story", listen: "listen on whatsapp", listenRequest: "listen", tellMeMore: "Tell me more about", talk: "Talk about it on WhatsApp", more: "More from furo", play: "Play “Spot the fake”",
    footer: "furo keeps track of what you read here to choose your next stories better.",
    gap: "Fill the gap", missing: "missing words", right: "Spot on.", wrong: (a: string) => `Not this time. It was “${a}”.`,
    score: (r: number, p: number) => `Your score: ${r} of ${p}.`,
    about: "What you think of the subject", moreOfThis: "More of this", lessOfThis: "Less of this", noted: "Noted. It counts from the next edition.", undone: "Fine, undone.",
    fake: "Spot the fake", back: "Back to the story", making: "Making today's game. It takes a minute or two.", unavailable: "No game today: not enough stories passed the check.",
    howTo: "Two are true, one is not. Tap the lie.", caught: "You caught the lie.", wasTrue: (l: string) => `That one was true. ${l} was the fake.`, isFake: "Fake.", isTrue: "True.",
  },
  pt: {
    locale: "pt-BR", retry: "Não consegui registrar. Tente de novo.",
    readOriginal: "Ler a reportagem original", listen: "ouvir no whatsapp", listenRequest: "ouvir", tellMeMore: "Me conta mais sobre", talk: "Conversar sobre isso no WhatsApp", more: "Mais do furo", play: "Jogar “Qual é a falsa?”",
    footer: "O furo registra o que você lê aqui para escolher melhor as suas próximas notícias.",
    gap: "Manchete furada", missing: "palavra que falta", right: "Na mosca.", wrong: (a: string) => `Não foi dessa vez. Era “${a}”.`,
    score: (r: number, p: number) => `Seu placar: ${r} de ${p}.`,
    about: "O que achou do assunto", moreOfThis: "Quero mais disso", lessOfThis: "Menos disso", noted: "Anotado. Vale a partir da próxima edição.", undone: "Tudo bem, desfiz.",
    fake: "Qual é a falsa?", back: "Voltar para a notícia", making: "Estou montando o jogo de hoje. Leva um ou dois minutos.", unavailable: "O jogo de hoje não saiu: faltou notícia que passasse na checagem.",
    howTo: "Duas são verdade, uma não. Toque na mentira.", caught: "Você pegou a mentira.", wasTrue: (l: string) => `Essa era verdade. A falsa era a ${l}.`, isFake: "Falsa.", isTrue: "Verdade.",
  },
};

export const texts = (language: Language) => TEXTS[language] ?? TEXTS.en;
