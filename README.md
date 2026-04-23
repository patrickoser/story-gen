# Social AI Video Gen

Automated pipeline for generating social media content — short story Reels with AI narration.

## Workflows

| Workflow | Description | Status |
|---|---|---|
| `workflow_short_story/` | Short story → Reel → Instagram | ✅ Ready |

---

## Workflow 1: Short Story Reel

Generates a narrated short-story Instagram Reel end-to-end with a single command.

### What it does
1. **Story** — Claude generates a ~120-word short story (~55 seconds narrated)
2. **Images** — Flux 2 (fal.ai) generates one scene image per story beat
3. **Narration** — ElevenLabs TTS reads the story aloud
4. **Video** — Assembles images + audio using Ken Burns pan/zoom effects (or RunwayML AI video)
5. **Caption** — Claude writes an Instagram caption with hashtags
6. **Review** — Discord bot sends you the video + caption with Approve/Reject buttons
7. **Publish** — On approval, posts the Reel to Instagram automatically

---

## Setup

### 1. Install dependencies

Requires **Python 3.11+** and **FFmpeg** (must be on PATH).

```bash
pip install -r requirements.txt
```

To install FFmpeg on Windows:
```bash
winget install ffmpeg
```

### 2. Configure API keys

Copy `.env.example` to `.env` and fill in your keys:

```bash
cp .env.example .env
```

| Key | Where to get it |
|---|---|
| `ANTHROPIC_API_KEY` | https://console.anthropic.com |
| `FAL_KEY` | https://fal.ai/dashboard |
| `ELEVENLABS_API_KEY` | https://elevenlabs.io/app |
| `ELEVENLABS_VOICE_ID` | ElevenLabs voice library — copy the ID |
| `RUNWAYML_API_SECRET` | https://runwayml.com/api (only for AI video mode) |
| `DISCORD_BOT_TOKEN` | https://discord.com/developers/applications |
| `DISCORD_REVIEW_CHANNEL_ID` | Right-click channel in Discord (with Developer Mode on) |
| `INSTAGRAM_ACCOUNT_ID` | Meta Business Suite |
| `META_ACCESS_TOKEN` | Meta Developer Console — long-lived page token |

### 3. Discord bot setup (one time)

1. Go to https://discord.com/developers/applications
2. Click **New Application** → name it (e.g., "Content Reviewer")
3. Go to **Bot** → click **Add Bot** → copy the **Token** → paste as `DISCORD_BOT_TOKEN`
4. Under **Bot** → enable **Message Content Intent**
5. Go to **OAuth2 → URL Generator** → select `bot` scope → select permissions: `Send Messages`, `Attach Files`, `Embed Links`
6. Open the generated URL in your browser → add the bot to your private server
7. In Discord → **Settings → Advanced → Developer Mode** → enable it
8. Right-click your review channel → **Copy Channel ID** → paste as `DISCORD_REVIEW_CHANNEL_ID`

### 4. Instagram setup (one time)

Instagram requires a **Business or Creator account** connected to a **Facebook Page** and a **Meta Developer App** with Content Publishing API access.

1. Convert your Instagram to a Business/Creator account
2. Connect it to a Facebook Page (required by Meta)
3. Go to https://developers.facebook.com → create a new app
4. Add **Instagram Graph API** product
5. Request **instagram_content_publish** permission
6. Generate a long-lived access token (valid 60 days — see Meta docs to automate refresh)
7. Copy your **Instagram Account ID** from Business Suite → `INSTAGRAM_ACCOUNT_ID`

> **Note:** Content Publishing API approval can take up to 5 business days for new apps.

---

## Running the pipeline

```bash
cd workflow_short_story

# Ken Burns mode (default) — images with cinematic pan/zoom
python main.py

# Specify genre
python main.py --genre horror
python main.py --genre fantasy
python main.py --genre sci-fi

# AI video mode — RunwayML animates each scene (requires RUNWAYML_API_SECRET)
python main.py --mode ai-video --genre inspirational
```

### Available options

| Flag | Options | Default |
|---|---|---|
| `--mode` | `ken-burns`, `ai-video` | `ken-burns` |
| `--genre` | `inspirational`, `horror`, `fantasy`, `sci-fi` | `inspirational` |

---

## Output structure

```
output/
├── stories/          # Run metadata JSON (story text, scene list, paths, post ID)
├── images/           # Scene images per run
├── audio/            # Narration MP3 files
├── final/            # Assembled MP4 videos
└── pipeline.log      # Full run logs
```

All output is preserved even for rejected runs — nothing is deleted automatically.

---

## Cost per run (approximate)

| Component | Ken Burns mode | AI video mode |
|---|---|---|
| Story + Caption (Claude) | ~$0.01 | ~$0.01 |
| Images (Flux 2, 5-6 scenes) | ~$0.05–0.15 | ~$0.05–0.15 |
| Narration (ElevenLabs) | ~$0.05–0.10 | ~$0.05–0.10 |
| Video (FFmpeg, local) | $0.00 | — |
| Video (RunwayML, 5-6 clips) | — | ~$0.50–2.00 |
| **Total** | **~$0.10–0.30** | **~$0.60–2.30** |

---

## Future roadmap

- `--story-file <path>` flag to inject your own written stories (skip Step 1)
- YouTube Shorts publishing
- TikTok publishing
- Scheduled runs (daily/weekly automation)
- Subtitle/caption overlay on video
