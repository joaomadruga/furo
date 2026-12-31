---
name: nino
source: nino-brand-book.html
colors:
  ink: "#16141F"
  air: "#F8F9FC"
  sky: "#A9D2FF"
  butter: "#FFE394"
  apricot: "#FFBE7D"
  coral: "#FF9277"
  blush: "#FFB9CB"
  lilac: "#CBBBFF"
  mint: "#BFECD6"
  night: "#1B1730"
  milk: "#FFFFFF"
typography:
  headline: { fontFamily: Literata, fontWeight: 600, letterSpacing: -0.034em, lineHeight: 1.0 }
  body: { fontFamily: Schibsted Grotesk, fontWeight: "450-680" }
  data: { fontFamily: Geist Mono, fontWeight: 500 }
rounded: { panel: 44px, pill: 9999px }
---

# nino: design

Padrão visual do projeto, tirado de [`nino-brand-book.html`](nino-brand-book.html). **Se os dois divergirem, vale o brand book.** A versão clara e colorida, em [`furo-brand-book-light.html`](furo-brand-book-light.html), não é mais usada.

O produto se chama **nino**, sempre em minúsculas e sem til. Antes se chamava furo. Neste guia, "furo" é só a palavra comum, a abertura por onde a luz entra.

O código usa as mesmas cores em [`nino/render/kit.css`](nino/render/kit.css), que é o kit dos modelos e das ilustrações.

Salvo indicação, medidas em px valem para imagens de 1080 px de largura. Itens com **≈** foram lidos das peças prontas ou convertidos do CSS da capa interativa; os demais são regra escrita no brand book.

## 1. Ideia

**Let some light in.** Um furo é por onde a luz entra. Todo gradiente nasce de um furo: do "o", de uma foto ou de trás do Peek.

1. **Não há luz sem furo.** Nada de manchas soltas, cards de vidro, orbes ou brilhinhos.
2. **A foto é verdadeira.** Real, creditada, sem tinta, filtro ou grão. Ela colore a página; a página nunca a colore.
3. **Um sólido na luz suave.** Palavras, logo e Peek são sempre Ink, quase preto.

**Sensação:** curioso, atento, direto, um pouco atrevido e breve. Um amigo esperto no café da manhã.

| Frase | Uso |
|---|---|
| Let some light in. | Marca, anúncios, lançamento |
| News that talks back. | Perfil, lojas, redes |
| You'll know how it ends. | Palpites e resultados |

## 2. Cores

```css
:root {
  --ink: #16141F;  --air: #F8F9FC;  --milk: #FFFFFF;  --night: #1B1730;
  --sky: #A9D2FF;  --butter: #FFE394;  --apricot: #FFBE7D;  --coral: #FF9277;
  --blush: #FFB9CB;  --lilac: #CBBBFF;  --mint: #BFECD6;
}
```

| Cor | Papel |
|---|---|
| Ink | Todas as palavras, o logo, o Peek, os botões e as pílulas |
| Air | O ponto claro da luz e o texto sobre Ink ou Night |
| Milk | Painéis e as marcas do Peek |
| Sky, Butter, Apricot, Coral, Blush, Lilac, Mint | Como luz, misturadas, e nas ilustrações. Nunca um fundo chapado |
| Night | A página Extra |

Só dentro de uma luz: Yolk `#FFC23A`, Flame `#FF5A36`, Plum `#4A2A5E`, Mist `#DCE3EC`, Fog `#EEF1F5`.

- **Exceção do app:** o quiz do site usa Mint e Blush para certo e errado.
- Contraste: o brand book pede 7:1. O código reprova abaixo de **4,5:1**, ou 3:1 a partir de 60 px.

## 3. Luz

### Da foto (padrão da capa)
Toda manhã o código tira as cores da foto principal, espalha a partir do furo, suaviza e põe grão. A função de referência é `fromPhoto()` no brand book, e a versão em Python está em [`nino/render/light.py`](nino/render/light.py):

1. Desenhar a foto, em modo *cover*, em 33 × 35 px dentro de uma tela de 68 × 85, na posição (17, 10).
2. Estender as bordas até preencher a tela e converter para OKLab.
3. Aplicar desfoque gaussiano com sigma de 17% da largura.
4. Limitar a saturação: ganho máximo 2.6, croma máximo 0.125.
5. Comprimir a luminosidade para 0.875 a 0.975, mais clara perto do furo.
6. Ampliar para o tamanho final e aplicar o grão. A foto original entra por cima, intacta.

### As cinco luzes

No código são `--first-light`, `--clear`, `--blossom`, `--overcast` e `--extra`, calculadas pela receita abaixo e com grão. As capas sem foto sorteiam entre as três primeiras; notícia pesada usa Overcast. `--halo: x y raio`, em frações da página, põe o ponto mais claro atrás do Peek.

| Luz | Quando |
|---|---|
| **First light** | Dia a dia: perfil, quiz, áudio, anúncios |
| **Clear** | Boas-vindas e "spot the fake" |
| **Blossom** | Palpites. A história mantém esta luz da pergunta ao resultado |
| **Overcast** | Notícia pesada e checagem. Fica uniforme |
| **Extra** | Só notícia urgente, menos de 1 em cada 10 edições |

Cada fonte é `[x, y, raioX, raioY, cor, peso]`, com posições e raios em fração da tela:

```js
const LIGHTS = {
  "first light": ["#A9D2FF", [[.5,1.08,1.1,.34,"#FF9277",9],[.5,.8,1.2,.19,"#FFBE7D",6],[.5,.55,1.2,.2,"#FFE394",4.5],[.35,.32,.9,.17,"#F8F9FC",2.2],[.15,0,.8,.34,"#A9D2FF",5],[1,.05,.55,.34,"#CBBBFF",4]]],
  "clear":       ["#A9D2FF", [[.95,1,.7,.42,"#FFE394",7],[.05,.8,.7,.42,"#BFECD6",6],[.15,.05,.8,.42,"#A9D2FF",5],[.75,.42,.5,.3,"#F8F9FC",4]]],
  "blossom":     ["#FFB9CB", [[.05,.05,.8,.5,"#CBBBFF",6],[.95,1,.8,.45,"#FFBE7D",6],[.05,.95,.6,.4,"#FFB9CB",4],[.8,.3,.5,.3,"#F8F9FC",3.5]]],
  "overcast":    ["#EEF1F5", [[.2,.1,.8,.5,"#DCE3EC",2],[.9,.9,.7,.5,"#F8F9FC",2]]],
  "extra":       ["#1B1730", [[.5,.32,.235,.125,"#FFC23A",16],[.5,.32,.3,.152,"#FF5A36",4],[.5,.31,.5,.2,"#4A2A5E",1]]],
};
// Por pixel (u,v), em OKLab: média ponderada da cor base (peso .55) com cada fonte
// g = peso * exp(-1.6 * (((u-x)/raioX)**2 + ((v-y)/raioY)**2))
```

- **Na página da notícia**, a luz é sempre a da foto (ou da capa, sem foto): a receita acima reduzida a cinco cores, em `nino/tones.py`. As cinco luzes ficam para as peças sem imagem.
- Com Peek na página, o ponto mais claro fica **atrás dele**.
- **Grão:** ruído fino, cerca de 5 níveis em 255, aplicado por último e nunca sobre fotos.

## 4. Tipografia

| Fonte | Uso | Ajuste |
|---|---|---|
| **Literata SemiBold** | Manchetes e uma palavra grande | Tamanho óptico 38, tracking -3.4%, entrelinha 1.0 |
| **Schibsted Grotesk** | Tudo que se lê ou toca | Pesos 450 a 680 |
| **Geist Mono Medium** | Datas, créditos e fatos preenchidos pela máquina | Tracking -2%, ou -4% em cards |

As três usam a SIL Open Font License. O site ainda usa também a Gabarito. As versões completas, com todos os acentos do português, estão em `nino/render/assets/`.

**Tamanhos mínimos**

| Texto | Imagem de 1080 px | Card de 1200 px |
|---|---|---|
| Manchete | 104 | 84 |
| Leitura | 44 (40 em afirmações e revelações) | Não usa |
| Rótulos | 40 | 40 (34 ao lado de foto ou ilustração) |
| Fonte da notícia ou da checagem | 32 | 32 |
| Crédito da foto | 30 | 30 |

**Limites de texto.** Passou do limite, reescreva; não reduza abaixo do mínimo.

| Texto | Limite |
|---|---|
| Manchete da capa | 2 linhas, ~32 caracteres; 3 linhas em notícia pesada |
| Linha abaixo dela | 2 linhas, ~80 caracteres |
| Manchete do card | 3 linhas, ~32 caracteres |
| Pergunta do palpite | 3 linhas, ~45 caracteres |
| Afirmação checada | 2 linhas, ~62 caracteres |

## 5. Layout, forma e profundidade

- Margem lateral de **60 px**; painéis brancos começam em **44 px**. Margem inferior de 44 a 64 px.
- **Painéis:** branco a 95%, canto de 44 px, ou 40 px para afirmações.
- **Pílulas:** totalmente redondas.
- **Sombra:** `0 24px 60px -30px rgba(40,30,70,.35)`.
- Texto alinhado à esquerda. ≈ Logo no canto superior esquerdo; data ou rótulo no superior direito.

## 6. Marca

### Logo
- O n e o i vêm da Literata, a fonte das manchetes. O "o" parte do da Literata, com um furo oval mais aberto e um rabinho pontudo, como as serifas. Os três já estão em contornos: não digitar o nome na fonte.
- O "o" é primeiro uma letra. O rabinho lembra um balão de conversa e o furo é uma **abertura real**, que deixa ver a página.
- **Cor:** Ink em qualquer página clara, liso, sem contorno.
- **Branco**, liso, só sobre Ink, Night ou Extra.
- **O "o"** sozinho quando o nome já aparece; **Peek** em ícones pequenos e figurinhas.
- **Respiro:** um furo de cada lado. **Mínimo:** 60 px na tela, 15 mm impresso. Nas peças, 232 px, ou 180 px ao lado de uma foto ou ilustração. Como as letras são as da manchete, deixar um respiro entre os dois, para o logo não parecer a primeira linha do título. A proporção é 362,3 × 131.
- **Não** contornar, preencher com cor, inclinar, pôr sobre foto nem redesenhar.

### Peek
O mascote é o "o" acordado, com o corpo mais redondo que o da letra: **Ink em qualquer luz, com duas marcas brancas**. Só as figurinhas levam contorno branco, porque o preto some no modo escuro do WhatsApp.

- Sem globo ocular, boca, braços ou sobrancelhas. O comprimento e a curva das marcas fazem a atuação.
- Olha para a história. Pode espiar o leitor, mas não encara.
- **Nunca aparece em notícia pesada.**

| Expressão | Quando | SVG no brand book |
|---|---|---|
| Hello | Padrão | `peek-hello` |
| Reading | Olhando uma história | `peek-reading` |
| Looking up | Apontando uma manchete | `peek-looking-up` |
| Extra! | Notícia urgente | `peek-extra` |
| You called it | Acertou | `peek-you-called-it` |
| Quiet day | Nada grande hoje | `peek-quiet-day` |
| Not sure | Falta contexto | `peek-not-sure` |
| Thinking | Preparando uma resposta | `peek-thinking` |

Outros SVGs: `nino-wordmark`, `nino-wordmark-white`, `nino-o`, `peek-icon`. Todos podem ser baixados nos botões do brand book.

### Forma do furo
Silhueta que recorta as fotos e forma o corpo do Peek, em `viewBox="-44 -47 92 96.5"`:

```text
M-37.31 17.87C-36.80 19.37 -36.47 20.92 -36.21 22.48C-35.47 26.98 -35.66 31.44 -36.79 35.86C-37.29 37.81 -38.18 39.87 -38.29 41.88C-38.35 42.98 -38.09 44.11 -37.32 44.92C-36.54 45.73 -35.42 46.05 -34.32 46.04C-32.76 46.03 -31.20 45.52 -29.70 45.13C-28.41 44.80 -27.12 44.47 -25.82 44.16C-22.49 43.37 -19.13 42.71 -15.75 42.20C-11.38 41.55 -6.97 41.14 -2.55 41.02C1.77 40.89 5.86 41.06 10.18 40.45C28.77 37.80 42.05 24.65 44.52 5.99C45.82 -3.77 44.71 -14.45 40.07 -23.22C34.54 -33.67 24.63 -40.55 13.14 -42.93C9.13 -43.76 5.04 -44.03 0.95 -43.97C-6.73 -43.86 -14.39 -42.28 -21.14 -38.50C-34.63 -30.94 -40.78 -17.46 -40.98 -2.40C-41.02 1.26 -40.79 4.94 -40.11 8.55C-39.74 10.51 -39.23 12.45 -38.59 14.35C-38.19 15.53 -37.72 16.69 -37.31 17.87Z
```

## 7. Sinais

O mesmo conjunto serve a palpites e checagens. **Mostre sempre a palavra junto**; forma e palavra funcionam sem cor.

| Forma | Palpite | Checagem | SVG |
|---|---|---|---|
| Disco com furo pequeno | Called | Não usa | `called` |
| Metade cheia | Waiting | Missing context | `waiting-or-missing-context` |
| Anel aberto | Settled | True | `true-or-settled` |
| Disco cheio | Não usa | False | `false` |
| Anel tracejado | Não usa | Can't tell yet | `cant-tell-yet` |

## 8. Peças no WhatsApp

Todas as peças usam os modelos de `nino/render/ready_made.py`; o código renderiza e mede. **A ordem é sempre a mesma:** logo e nome da peça no topo, um elemento principal, e a fonte pequena embaixo. O logo e o nome do jogo nunca saem.

| Peça | Tamanho | Conteúdo |
|---|---|---|
| Manchete furada | 1200 × 628 | O nome do jogo e a manchete com um furo; depois, a mesma manchete com o furo preenchido pela resposta, a foto ou a ilustração, e a fonte. Na hora da resposta entra um selo com uma chama e a streak, entre a fonte e o Peek |
| Capa da notícia | 1190 × 700 (17:10) | A foto da história no furo, ou uma ilustração, com o logo, a manchete e o veículo |
| Qual é a falsa? | 1080 × 1080, três no carrossel | Rótulo do jogo, letra e manchete. O rótulo é obrigatório nos três: um print nunca pode parecer notícia |
| Veredito | 1080 × 1080 | A afirmação entre aspas, o sinal, a palavra, o motivo, a fonte e a hora |
| Assuntos das boas-vindas | 1080 × 1080 | Uma foto real, o nome do assunto e o crédito |
| Figurinhas | 512 × 512, WebP animado | Peek, com o motor de movimento do brand book |

**O WhatsApp corta a imagem do carrossel sozinho.** Cartão com texto: formato largo, cerca de 17:10. Cartão sem texto: quadrado. A proporção varia com o aparelho, então na capa da notícia o texto e o logo ficam a 68 px das laterais e 54 px do topo e da base. O código confere.

**Foto no furo.** A foto preenche o canto superior direito, sem respiro no topo nem na direita, e deixa um respiro embaixo (60 px na capa). O círculo é maior que a imagem e continua para fora dela, com o canto caindo dentro dele. A forma nunca é completada nem deformada: o lado esquerdo, o rabicho e a base aparecem inteiros. O rabicho do balão e o lado do texto continuam inteiros. O texto fica a pelo menos 28 px dela.

**De onde vem a foto.** Da página da própria notícia: é a imagem que o veículo escolheu para compartilhar. A fonte da foto é o veículo, que já aparece na peça; não há linha de crédito para o fotógrafo. O Redator olha a foto antes e confia na escolha do veículo: foto de arquivo vale. Ele só recusa ilustração, logo, montagem, imagem com texto ou marca-d'água por cima, cena de sofrimento e foto que acuse alguém do que a notícia não diz. Sem foto boa, entra uma ilustração; em notícia pesada, só as palavras. As das boas-vindas estão em [`nino/render/assets/photos`](nino/render/assets/photos/README.md), com fonte e licença.

**Ilustração, só quando não há foto.** Um objeto só, da própria notícia, que se reconhece pela silhueta. Traço Ink de 12 unidades em 600, cantos redondos, preenchido com as cores do kit, solto sobre a luz e sem fundo. O Redator propõe três objetos e desenha os três; um segundo olhar diz o que um estranho veria, e o melhor entra. Se nenhum serve, tenta mais três; depois disso, entra o Peek. Nunca em notícia pesada, nunca pessoas, logos ou letras. É a única exceção à regra de que as cores suaves só existem como luz.

| Veredito | Sinal |
|---|---|
| Verdade | `true-or-settled` |
| Falso | `false` |
| Fora de contexto | `waiting-or-missing-context` |
| Sem confirmação | `cant-tell-yet` |

**O código reprova:** texto que não veio do Checador, texto faltando, letra abaixo de 30 px, contraste baixo, sobreposição, corte, texto a menos de 24 px da borda e falta do logo.

### Capa da manhã (brand book, ainda sem uso no código)
Medidas ≈, convertidas da capa interativa para 1080 px:

| Elemento | Posição e tamanho |
|---|---|
| Logo | Esquerda 60, topo 50, largura 216 |
| Nome e data | Direita 60, topo 50, Geist Mono, à direita |
| Foto no furo | Esquerda 275, topo 149, largura 527, com halo branco suave |
| Crédito | Vertical na borda direita, 30 px |
| Bloco de texto | Laterais 60, base a 200 do fim: motivo 40, manchete 104 a 112, linha 44 |
| Pílula do palpite | Laterais 48, base 45, altura 117, com Peek pequeno |

**Variações**
- **Pesada:** luz Overcast; saem nome, motivo, palpite, Peek e halo. Manchete em até 3 linhas.
- **Extra:** fundo Night, texto Air, brilho Yolk e Flame atrás do furo. A manchete começa com "Extra:". O logo fica dormindo.
- **Sem foto:** Peek ocupa o lugar do furo, sobre uma das cinco luzes.

### Palpite
- Luz Blossom do início ao fim. ≈ No topo, a sequência Called, Waiting, Settled, com só o estado atual escrito.
- O resultado traz um painel com: *You said*, *What happened*, *Settled by*, *Your calls*.
- Sem apostas, prêmios ou porcentagens inventadas.

### Checagem
Luz Overcast, afirmação recebida no alto, painel branco com sinal e palavra, depois motivo, fonte e hora.

### No WhatsApp
A capa chega primeiro, depois o carrossel e a conversa. Perguntas, botões e encaminhamentos são os nativos: **o WhatsApp desenha os próprios balões e botões**. A marca aparece nas imagens e na voz.

## 9. Voz

Frases curtas e palavras simples. Diga a fonte. No máximo uma piada por edição, nunca sobre quem está em apuros.

| Diga | Não diga | Por quê |
|---|---|---|
| Call | Bet | Não há dinheiro nem prêmio |
| Here's what happened | The scoop | O nino escolhe, explica e acompanha; não fez a reportagem |
| Back at 18:00 | Stay tuned | Dê uma hora com que se possa contar |
| O número, com a fonte | Uma porcentagem chutada | Só porcentagens vindas de uma fonte |

| Situação | Exemplo |
|---|---|
| Acertou | You called it on Tuesday at 8:12. |
| Errou | Not this time. Here's what happened. |
| Não sabemos | We don't know yet. Back at 18:00. |
| Dia pesado | Floods in Charleston: what we know. |

## 10. Movimento

**Nada desliza. As coisas abrem.**

| O quê | Tempo |
|---|---|
| Ciclo do logo | 6.4 s |
| O furo fecha | Em 1.9 s, durante 0.16 s |
| As marcas abrem | Até 2.24 s |
| Uma piscada | Em 3.0 s |
| O furo volta | Até 4.76 s |
| Luz | Deriva até 5% da página; troca em menos de 1 s |

No site, a resposta da Manchete furada **abre** o furo e fura o dia no cartão da semana: um papel Ink com furos, e uma luz só atrás de todos. Os papéis do furador são a única coisa que voa, junto com os polegares da opinião.

### Figurinhas
O movimento vem do motor aprovado no brand book, copiado sem mudanças em `nino/render/assets/peek.js`. Não se desenha movimento novo à mão.

| Figurinha | Movimento | Duração |
|---|---|---|
| Boas-vindas | `hole`: vira um furo, espia lá de dentro e salta de volta | 8 s |
| Acertou | `done`: quica e comemora | 4 s |
| Errou | `blocked`: balança a cabeça | 4 s |

A duração é múltipla de 4 s, uma respiração do Peek, para o fim emendar no começo. Limites do WhatsApp: 512 × 512, 500 KB e 10 s. A API não aceita GIF; a figurinha animada toca sozinha.

Com `prefers-reduced-motion`, logo e luz ficam parados e o Peek só se move quando pedido.

## 11. Acessibilidade

- Contraste de 4,5:1 no pior ponto do fundo; 3:1 a partir de 60 px.
- Nenhum significado depende só da cor.
- **Alt text:** a notícia primeiro, depois o design. Ex.: "nino cover for Maya, Thursday 2 April. Photo: a rocket lifting off. Headline: Round the Moon, then home."

## 12. Antes de publicar uma peça

- [ ] A luz vem de um furo?
- [ ] A foto é real, creditada e sem alteração? Nunca gere foto de notícia.
- [ ] Só Ink nas palavras, ou Air sobre Ink e Extra?
- [ ] O texto respeita limites e tamanhos mínimos?
- [ ] A fonte aparece?
- [ ] Notícia pesada está sem Peek, nome, palpite e piada?
- [ ] Os dados de exemplo foram trocados?

**Pendências do brand book:** testar grão e gradientes na compressão do WhatsApp (iPhone e Android), testar a leitura do logo com quem não o conhece, verificar as marcas "nino" e "Peek", ouvir de quem fala espanhol como soa o nome (fica a um til de *niño*) e conferir as regras de uso de cada foto.
