import type { Language } from "./texts";

/** Three stories chosen by hand. They stay: change them here. What each person "says" is an example. */
const PHOTOS = ["octopus", "moon", "dunes"] as const;
export const photos = PHOTOS.map((p) => `/photos/${p}.webp`);
export const credits = [
  { by: "Paola Ayotte/NOAA", url: "https://commons.wikimedia.org/wiki/File:PMNM_-_Day_octopus_(Octopus_cyanea)_peeks_out_of_lobe_coral_at_French_Frigate_Shoals._(26820992130).jpg" },
  { by: "NASA", url: "https://commons.wikimedia.org/wiki/File:Earthset_(art002e009288).jpg" },
  { by: "Julius Dadalti", url: "https://commons.wikimedia.org/wiki/File:Len%C3%A7%C3%B3is_Maranhenses_2018_(cropped).jpg", license: "CC BY-SA 4.0" },
];

type Link = { name: string; url: string };
type Story = { said: string; headline: string; source: Link };

const en = {
  title: "nino: the news you want, early every day",
  description: "Say out loud what you want to follow and get up to three stories each morning on WhatsApp, always with the source.",
  other: "português", start: "start",
  headline: "the news you want, early every day.", sub: "up to three each morning, on whatsapp, always with the source.",
  phone: "your whatsapp number, with the country code", example: "+1 415 555 0123", consent: "by continuing, you agree to get messages from nino on whatsapp.",
  ask: "tell me what you want to follow.", listening: "i’m listening.", ideas: "your city, your team, your work, anything.",
  speak: "talk", stop: "done", preferWriting: "i’d rather type", preferTalking: "i’d rather talk", privacy: "deepgram turns the audio into text. we keep only the text.",
  thinking: "taking notes…", heard: "here’s what i heard:", yes: "that’s it", saving: "saving…", fix: "fix it", again: "record again",
  write: "what do you want to follow?", topics: "solar energy, the lakers, what’s new in ai…",
  closed: "i’m still being tested.", closedWhy: "for now i only talk to the numbers on the list. come back soon.",
  done: "got it. now say hi.", ready: "the message is already written. just send it.", open: "open whatsapp", callMe: "i’d rather nino messaged me",
  message: (seal: string) => `hi, nino!${seal} i told you on the site what i want to follow.`,
  invite: { calling: "calling…", sent: "done, check your whatsapp.", failed: "i couldn’t message you. use the button to say hi." },
  problems: {
    number: "check the number. outside brazil, start with + and the country code.", microphone: "i couldn’t use the microphone. type it for me.", silence: "i didn’t hear anything. try again, a bit closer?",
    unclear: "i didn’t get that. say it again?", tooMany: "that was a lot of recordings in a row. type it for me.", lost: "the audio didn’t arrive. type it for me.",
    empty: "tell me at least one topic.", wait: "too many tries. wait an hour and try again.", unsaved: "i couldn’t save it. try again.",
  },
  news: "you talk. by\u00a0morning, it’s\u00a0here.",
  stories: [
    { said: "tell me weird things about animals", headline: "Octopuses caught punching fish, sometimes for no clear reason", source: { name: "Live Science", url: "https://www.livescience.com/octopuses-punch-fish.html" } },
    { said: "anything about space", headline: "Artemis II crew goes farther from Earth than anyone before", source: { name: "NASA", url: "https://www.nasa.gov/news-release/nasas-artemis-ii-crew-eclipses-record-for-farthest-human-spaceflight/" } },
    { said: "i want to know where to travel", headline: "Brazil’s desert of lagoons becomes a World Heritage Site", source: { name: "UNESCO", url: "https://whc.unesco.org/en/list/1611" } },
  ] as Story[],
  check: "saw it in the group chat? forward\u00a0it.", claim: "Drinking cold water after a meal causes cancer!!! Tell everyone", verdict: "False",
  why: "Cold water does not cause cancer. Snopes found no support for it in the medical literature.",
  proof: [{ name: "Snopes", url: "https://www.snopes.com/fact-check/drinking-cold-water-meals-cause-cancer/" }, { name: "Rappler", url: "https://www.rappler.com/newsbreak/fact-check/drinking-cold-water-causes-health-problems-warm-cures-cancer/" }] as Link[],
  end: "tell me what you\u00a0want\u00a0to\u00a0know.", examples: "the stories are real, the requests are examples.", credit: "photos:", cropped: "cropped",
};

const pt: typeof en = {
  title: "nino: suas notícias, todo dia cedo",
  description: "Conte em voz alta o que você quer acompanhar e receba até três notícias por manhã no WhatsApp, sempre com a fonte.",
  other: "english", start: "começar",
  headline: "as notícias que você quer, todo dia cedo.", sub: "até três por manhã, no whatsapp, sempre com a fonte.",
  phone: "seu whatsapp, com ddd", example: "(81) 99999-0000", consent: "ao continuar, você aceita receber mensagens do nino no whatsapp.",
  ask: "me conta o que você quer acompanhar.", listening: "tô ouvindo.", ideas: "sua cidade, seu time, seu trabalho, o que for.",
  speak: "falar", stop: "pronto", preferWriting: "prefiro escrever", preferTalking: "prefiro falar", privacy: "o deepgram transforma o áudio em texto. a gente guarda só o texto.",
  thinking: "anotando…", heard: "ouvi isto:", yes: "é isso", saving: "guardando…", fix: "corrigir", again: "gravar de novo",
  write: "o que você quer acompanhar?", topics: "energia solar, o santa cruz, o que muda no inss…",
  closed: "ainda estou em teste.", closedWhy: "por enquanto só falo com os números da lista. volta daqui a pouco.",
  done: "anotado. agora me dá um oi.", ready: "a mensagem já vai escrita. é só enviar.", open: "abrir o whatsapp", callMe: "prefiro que o nino me chame",
  message: (seal) => `oi, nino!${seal} te contei no site o que quero acompanhar.`,
  invite: { calling: "chamando…", sent: "pronto, olha seu whatsapp.", failed: "não consegui te chamar. manda o oi pelo botão." },
  problems: {
    number: "confere o número: ddd e os 9 dígitos do celular.", microphone: "não consegui usar o microfone. me conta por escrito.", silence: "não ouvi nada. fala de novo, mais perto?",
    unclear: "não entendi. fala de novo?", tooMany: "foram muitos áudios seguidos. me conta por escrito.", lost: "o áudio não chegou. me conta por escrito.",
    empty: "me conta pelo menos um assunto.", wait: "muitas tentativas. espera uma hora e tenta de novo.", unsaved: "não consegui guardar. tenta de novo.",
  },
  news: "você fala. de\u00a0manhã, chega.",
  stories: [
    { said: "me conta coisas estranhas de bicho", headline: "Polvos são flagrados socando peixes, às vezes sem motivo aparente", source: { name: "Diário de Notícias", url: "https://www.dn.pt/vida-e-futuro/rufias-dos-oceanos-polvos-captados-a-esmurrar-peixes--13169974.html" } },
    { said: "tudo sobre espaço", headline: "Tripulação da Artemis II chega mais longe da Terra do que qualquer pessoa antes", source: { name: "O Povo", url: "https://www.opovo.com.br/noticias/mundo/2026/04/06/missao-lunar-artemis-2-bate-recorde-de-distancia-da-terra.html" } },
    { said: "quero saber para onde viajar", headline: "Lençóis Maranhenses viram Patrimônio Natural da Humanidade", source: { name: "Agência Gov", url: "https://agenciagov.ebc.com.br/noticias/202407/parque-nacional-dos-lencois-maranhenses-e-reconhecido-como-patrimonio-natural-da-humanidade" } },
  ],
  check: "chegou no grupo? me\u00a0encaminha.", claim: "Beber água gelada depois do almoço causa câncer!!! Repassem", verdict: "Falso",
  why: "Água gelada não causa câncer. O risco citado é de bebidas muito quentes.",
  proof: [
    { name: "AFP Checamos", url: "https://checamos.afp.com/especialistas-em-cancer-afirmam-que-nao-ha-relacao-entre-beber-agua-gelada-apos-refeicoes-e-o" },
    { name: "g1", url: "https://g1.globo.com/fato-ou-fake/noticia/2018/08/07/e-fake-que-agua-gelada-fecha-veias-do-coracao-cria-problemas-no-figado-e-causa-cancer-no-estomago.ghtml" },
  ],
  end: "me conta o que você\u00a0quer\u00a0saber.", examples: "as notícias são reais, os pedidos são exemplos.", credit: "fotos:", cropped: "recortada",
};

export type Texts = typeof en;
export type Problem = keyof Texts["problems"];
export const landing: Record<Language, Texts> = { en, pt };
export const LOCALE: Record<Language, string> = { en: "en", pt: "pt-BR" };
export const PATH: Record<Language, string> = { en: "/", pt: "/pt" };
