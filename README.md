<p align="center">
  <a href="https://ninonews.vercel.app"><img src="docs/readme/banner.svg" width="100%" alt="nino. News that talks back. A personal newspaper boy on WhatsApp that lives on a Fly.io Sprite."></a>
</p>

<p align="center">
  <b><a href="https://ninonews.vercel.app">Meet nino</a></b> ·
  <a href="#it-lives-on-a-sprite">The Sprite</a> ·
  <a href="#three-keys-that-never-get-in">The connectors</a> ·
  <a href="#run-it">Run it</a> ·
  <a href="docs/guide.md">Full guide</a>
</p>

Say what you want to follow. nino brings it every morning, checks what your family forwards, and comes back when an open question gets its answer. In English and Brazilian Portuguese, inside the app you already use.

**Built for Fly.io's Hack-mas on a Sprite, with three Sprites connectors: Deepgram, Firecrawl and Pinecone.** [What each one does](#three-keys-that-never-get-in).

<p align="center">
  <img src="docs/readme/edition.svg" width="49%" alt="Three story cards open one after the other, each with a photo and its source.">
  <img src="docs/readme/check.svg" width="49%" alt="A forwarded message says that cold water causes cancer. nino answers: False, with the source.">
  <img src="docs/readme/play.svg" width="49%" alt="A headline with a hole in it. The reader taps the right word and the streak grows.">
  <img src="docs/readme/listen.svg" width="49%" alt="A voice message plays. Two hosts tell the story, or experts debate it.">
</p>

<sub>The cards are drawn by nino's own renderer. The stories are real; the conversations are examples. The podcast voices are AI, and the message with every episode says so.</sub>

## It lives on a Sprite

A newspaper boy works in short bursts and has to remember everyone on the route. That is a Sprite: awake for the job, asleep after it, with the same disk every time.

<img src="docs/readme/sprite.svg" width="100%" alt="The Sprite sleeps. A WhatsApp message, a cron automation or a reader on the site wakes it, nino does the job, and it sleeps again.">

| The Sprite gives | nino uses it to |
|---|---|
| **Wake on request** | Answer WhatsApp and serve the story pages, with no server left running |
| **Automations** | Wake up for the morning edition and for [open fact-checks](nino/flows/fact_check.py) |
| **A disk that stays** | Keep each reader's memory, the queue and the voices. Jobs cut by a restart [run again](nino/db.py) |
| **`keep-awake`** | Finish long jobs: [up to 45 minutes](nino/flows/core.py) for a podcast |
| **A whole Linux computer** | Draw every card in [Chromium](nino/render/engine.py) and join each podcast into [one MP3](nino/flows/podcast.py) |
| **Services** | Run the agent and the [WhatsApp groups bridge](bridge/README.md) side by side, restarted if they fall |

One [script](deploy/sprite.sh) sets it all up. After that, every push to `main` that changes the agent is [tested and deployed](.github/workflows/deploy.yml).

## Three keys that never get in

nino reads web pages and forwarded messages from strangers all day, which is where prompt injection comes from. The Firecrawl, Pinecone and Deepgram keys stay out of its reach.

<img src="docs/readme/connectors.svg" width="100%" alt="nino calls Firecrawl, Pinecone and Deepgram through Sprites connectors. The key is added outside the Sprite, so a page that asks for it gets nothing.">

| Connector | What nino does with it | Code |
|---|---|---|
| **Deepgram** | **Hears and speaks.** Nova-3 turns the voice notes from the site into text. Flux TTS gives every person in the podcast a voice, in English and Brazilian Portuguese | [`deepgram.py`](nino/deepgram.py) |
| **Firecrawl** | **Reads.** Finds the news and reads each page, for editions and fact-checks | [`news.py`](nino/news.py) |
| **Pinecone** | **Introduces people.** Finds readers with a shared interest, so nino can invite them to a group. It gets interests, never a phone number or a message | [`community.py`](nino/community.py) |

Deepgram is the default for all speech. `SPEECH_PROVIDER=original` goes back to Whisper and to Kokoro, which runs on the Sprite's CPU.

nino [finds its connectors by itself](nino/config.py) with `sprite-env connectors find`. The same code runs on a laptop with ordinary keys.

## It does not make things up

<img src="docs/readme/agents.svg" width="100%" alt="The Reporter brings quotes, code drops the ones that are not in the page, the Writer writes, and the Checker compares the result with the source.">

Eight agents, each with one job: **nino** talks, the **Host** welcomes, the **Reporter** reads, the **Writer** writes and draws, the **Checker** doubts, the **Podcaster** plays every voice, the **Mediator** looks after groups, and the **Archivist** decides what to remember. No source, no verdict: that rule is [in code](nino/agents/checker.py), not in a prompt.

## Run it

**On your laptop**, talking to nino in the terminal. You need [uv](https://docs.astral.sh/uv/), an OpenAI key, a Firecrawl key and a Deepgram key.

```bash
uv sync && uv run playwright install chromium
cp .env.example .env     # OPENAI_API_KEY, FIRECRAWL_API_KEY and DEEPGRAM_API_KEY
uv run nino simulate
```

**On a Sprite**, with your settings in `.env`:

```bash
fly auth login
deploy/sprite.sh YOUR_ORG nino
```

Then connect Firecrawl, Pinecone and Deepgram under **Connectors** in the Fly.io dashboard and run the script again. WhatsApp, templates, costs and the site are in the [full guide](docs/guide.md).

---

<p align="center">
  Made by João and Gervásio for <a href="https://fly.io/hackmas/">Hack-mas 2026</a>.<br>
  <sub>Photos: Paola Ayotte/NOAA · NASA · <a href="https://commons.wikimedia.org/wiki/File:Len%C3%A7%C3%B3is_Maranhenses_2018_(cropped).jpg">Julius Dadalti</a>, <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>, cropped</sub>
</p>
