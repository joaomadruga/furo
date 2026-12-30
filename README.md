# furo

A personal newspaper boy that lives on WhatsApp. It brings the day's news, checks what you forward, and comes back when a story has an answer. It speaks English by default and Brazilian Portuguese with one tap.

Made by João and Gervásio for Fly.io's [Hack-mas 2026](https://fly.io/hackmas). It runs on a Sprite and uses the Firecrawl and Pinecone connectors.

## What it does

| You see | What happens |
|---|---|
| **Welcome** | One question by text, voice or topic list, then an optional game and the first edition |
| **Today's news** | Up to three stories in a carousel, chosen for the reader. They come first from [the news](https://thenewscc.beehiiv.com/) in Portuguese or [Morning Brew](https://www.morningbrew.com/) in English; other known outlets complete the edition. Each card has a short text and one button, which opens our page at once. The next message offers the audio |
| **Listen** | The reader picks one of two ways. “Ouvir a notícia”: two hosts tell the story. “Ouvir especialistas”: a moderator and three invented specialists debate it. Made only after the tap, up to 15 minutes |
| **The page** | The whole story with its source, a “Manchete furada” about it, “Quero mais disso” / “Menos disso”, and “Qual é a falsa?” |
| **Qual é a falsa?** (which one is fake?) | A carousel with three headlines, two true and one false. The false one is a debunked rumor or a company that does not exist |
| **Manchete furada** (headline with a hole) | A real headline with a hole in it and three buttons |
| **Forward it, furo checks it** | Text, a screenshot or audio becomes a sourced verdict: true, false, missing context or unconfirmed. Unconfirmed claims are checked again for about a week, and furo returns when it knows |
| **Groups** | furo invites readers who share an interest to a WhatsApp group, opens the subject and then moderates: quiet by default, it checks disputed facts and closes with a summary |
| **Conversation** | It answers questions about the news and remembers what you like |

Games are occasional: the reader asks for one, or accepts the invitation that comes with every third edition.

Readers can write `Português` or `English` to change the language at any time.

## How it works

```text
WhatsApp ⇄ Kapso ⇄ server ─→ queue (SQLite)
                                │
     edition, fixed order:  Reporter → Writer → Checker → artwork → send
     fact-check:   triage → Reporter → Checker → artwork → send
     podcast:      Producer → speakers in turns ⇄ Checker → voices → send
     conversation:          Furo (deepagents) → Archivist
```

| Agent | Role | File |
|---|---|---|
| Furo | Talks and calls the others | `furo/agents/furo.py` |
| Host | Welcomes a new reader and learns what they want | `furo/agents/host.py` |
| Reporter | Searches, reads and notes facts with literal quotes | `furo/agents/reporter.py` |
| Checker | Sees only the claim and the source, and gives the verdict | `furo/agents/checker.py` |
| Writer | Writes the news and the games, and designs the images in HTML/CSS | `furo/agents/writer.py` |
| Podcaster | Plans the episode, then plays each host, moderator and specialist as a separate agent | `furo/agents/podcaster.py` |
| Mediator | Moderates a group and decides when to stay silent | `furo/agents/mediator.py` |
| Archivist | Decides what is worth remembering | `furo/agents/archivist.py` |

All prompts are in `furo/agents/prompts.py`.

**Against making things up.** Code looks for each of the Reporter's quotes in the page and drops the ones it cannot find. The Checker rejects what the source does not support. An image can only show words that were already approved.

**The images.** The Writer returns HTML and CSS. Code cleans it, opens it without network or JavaScript, measures size, contrast, cuts and overlaps, and sends the problems back to be fixed. After three attempts, a ready-made design is used.

**The podcast.** `furo/flows/podcast.py` gives the turns and keeps the time. Each line is checked against the sources before the next speaker hears it. `furo/voice.py` records it with [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), an open model that runs on the server's CPU, with a cast for each language. Every episode says that the voices are AI. A recording is reused when another reader asks for the same story.

**The welcome.** The Host extracts interests from the introduction. Readers can skip the game or wait 60 seconds for the edition. Two hours later, furo asks about a story they opened. It offers fact-checking 23 hours after the last reply if they have not already used it. The pictures are ready-made; after editing `furo/render/onboarding.py`, run `uv run furo render-onboarding`.

**The groups.** `furo/community.py` finds the readers: one embedding per interest (OpenAI), kept and searched in Pinecone, which never gets a phone or a message. `furo match-groups` shows who would be brought together. The Mediator suggests one move after each pause, and `furo/flows/group.py` limits how often furo may speak. Groups use a second number and an unofficial connection, with the risks described in [bridge/README.md](bridge/README.md).

**The language.** `readers.language` is one setting per reader: `pt` by default for Brazilian numbers and `en` elsewhere. The first message has a button to change it, and the reader can also ask in the conversation. `furo/language.py` applies it to each task: `prompt()` adds the output language to the end of every agent's system prompt, and `tr(english, portuguese)` picks our own texts, the pictures, the voices, the templates and the country of the news search. The page follows the language of the story (`web/lib/texts.ts`).

**The memory.** The agent sees files under `/memories`, stored in SQLite and separated by reader. The profile and the index stay in context; it opens the rest when needed. Only the Archivist's notes are saved.

**The page and what it learns.** `web/` is a Next.js site. It has no database: its server calls the Python API in `furo/site.py` with a shared secret. The page measures reading (active time, scroll, finished, games, source) and sends running totals. `furo/interest.py` turns that into a level per subject, by code: more, keep, less or avoid. An explicit request always wins, a level needs at least three stories, and opening nothing in a day counts as nothing. The Reporter uses the levels to choose stories. The agent sees them in `/memories/interests.md`, and every story the reader received is a file in `/memories/stories/` that it can open or grep.

**The model.** Every written role uses `gpt-6-luna`, directly at OpenAI. The model and the reasoning effort of each role can be changed in `.env`.

## Run it locally

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run playwright install chromium
uv run furo get-voice     # the podcast voices, 350 MB
cp .env.example .env      # fill in OPENAI_API_KEY and FIRECRAWL_API_KEY
uv run furo doctor
uv run furo simulate      # talk in the terminal, without WhatsApp
uv run pytest
```

In the simulator, a number taps the matching button and `fwd: text` forwards a message.

## Connect WhatsApp

1. Create an account at [Kapso](https://kapso.ai) and connect your own number. A number that is also in the WhatsApp Business app (coexistence) can do both jobs: Kapso for the private chats and the [bridge](bridge/README.md) for the groups. Connecting it to Kapso unlinks every device, so link the bridge after that.
2. Fill in `KAPSO_API_KEY` and `KAPSO_PHONE_NUMBER_ID`.
3. Create `KAPSO_WEBHOOK_SECRET` and `TICK_SECRET`, each with `openssl rand -hex 32`.
4. List only your own phones in `ALLOWED_READERS`. Without it, anyone who writes spends your credits.
5. Deploy to the Sprite, as below.
6. Register the webhook with the command the script prints.
7. Say "oi" on WhatsApp.

To test the carousel alone, run `furo test-carousel 5583999990000` on the server behind `PUBLIC_URL`.

## Deploy to a Sprite

You need `fly` installed (`brew install flyctl`) and logged in (`fly auth login`).

1. Run `deploy/sprite.sh YOUR_ORG furo`. It creates the Sprite, installs furo, sets `PUBLIC_URL` to the Sprite's URL and starts the server. Run it again to update: the data stays.
2. In the Fly.io dashboard, under **Connectors**, connect **Firecrawl** and allow it for this Sprite. Do the same with **Pinecone** for the groups. The script never sends `FIRECRAWL_API_KEY` or `PINECONE_API_KEY`: the connectors keep the keys off the machine. Then run the script again; `ok firecrawl` means it works.
3. Register the webhook with the command the script prints.

**Automatic deploys.** `.github/workflows/deploy.yml` runs the tests and deploys on every push to `main` that changes the server. It needs one GitHub secret, `SPRITE_TOKEN`. The other keys never go to GitHub: they stay in the Sprite's `.env`. After changing your local `.env`, run the script yourself.

**Alarm clock.** A Sprite sleeps when idle. The script creates a Fly automation, `tick`, that wakes it every 15 minutes for editions, open fact-checks and onboarding follow-ups. The 23-hour message needs to run before the WhatsApp service window closes.

## Costs

Every call to OpenAI writes a log line with the model that answered, the tokens and the cost, and a row in the database. If the model that answered is not the one asked for, the log says `WRONG MODEL`.

```bash
uv run furo costs --days 7                                                              # this machine
fly sprites exec -o YOUR_ORG -s furo -- sh -c 'cd ~/furo && .venv/bin/furo costs'       # the Sprite
```

It adds up by day, model, step and task, with the average cost of one edition. The prices are in `furo/costs.py`; the bill is on OpenAI's dashboard. Only numbers are kept, never the conversations.

## The site

```bash
cd web && npm install
cp .env.example .env.local   # FURO_API_URL, SITE_SECRET and WHATSAPP_NUMBER
npm run dev
```

On Vercel, set the root directory to `web` and fill in `FURO_API_URL` (the Sprite's URL), `SITE_SECRET` and `WHATSAPP_NUMBER`. The landing page is `/` (see below). With `TEMPLATE_WELCOME` (see Templates), it also offers that nino writes first. Then set `SITE_URL`, the same `SITE_SECRET` and `WHATSAPP_NUMBER` in the server's `.env` and deploy it again.

**The landing page.** It is in English at `/` and in Portuguese at `/pt`, and a button changes the words in place. The texts, the three stories and their photo credits are in `web/lib/landing.ts`. Each reader starts in the language they used on the site. People leave their number and say aloud what they want to follow. `furo/transcribe.py` turns the voice note into text with the models in `TRANSCRIBE_MODELS`, in order: `whisper-1` closes on 26 February 2027, and `gpt-transcribe` then answers in its place. The audio is not kept. `furo/leads.py` keeps the text for 30 days at most. The button opens WhatsApp with a message that carries a hidden code, made of characters with no width, because WhatsApp only passes on the text of a link. When that message arrives, the code finds the text, even if the number is not the one typed on the site. If the code is lost, the number is used. nino then skips the first questions, and the Host reads what was said on the site as part of the conversation.

Opening a link does not reopen WhatsApp's 24-hour window. That is why the edition ends with a question answered in one tap.

## Templates

After 24 hours of silence, Meta only lets furo start a conversation with an approved template, which requires your own number. Without one, furo holds the edition and delivers it when you write.

```bash
uv run furo create-templates                  # creates furo_followup, furo_news and furo_welcome
uv run furo create-templates --handle "4::…"  # also creates furo_spot_the_fake, the carousel
```

`--handle` is the sample image, obtained from [Meta's upload API](https://developers.facebook.com/docs/graph-api/guides/upload). You can also create `furo_spot_the_fake` in the dashboard: marketing category, a body without variables, and three cards, each with an image and one quick-reply button.

Once approved, fill in `TEMPLATE_FOLLOWUP`, `TEMPLATE_NEWS`, `TEMPLATE_WELCOME` and `TEMPLATE_FAKE`.

## Look

Ink words over five soft lights. The standard is in [`design.md`](design.md) and [`furo-brand-book.html`](furo-brand-book.html), with sample images in [`examples/`](examples). Fonts are under the SIL Open Font License, in `furo/render/assets/`.
