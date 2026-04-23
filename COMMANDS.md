# Social AI Video Gen — Command Reference

All commands run from: `c:\Social-AI-Video-Gen\workflow_short_story\`

---

## Flags

| Flag | Options | Default | Description |
|------|---------|---------|-------------|
| `--mode` | `ken-burns` `ai-video` `kling` | `ken-burns` | Video assembly method |
| `--genre` | `inspirational` `horror` `fantasy` `sci-fi` `romance` | `inspirational` | Story genre and tone |
| `--model` | `sonnet` `opus` | `sonnet` | Claude model for story generation. `opus` produces higher quality stories (~$0.10 more per run) |
| `--setting` | Any string in quotes | _(none)_ | Time period or place (e.g. `"medieval"` `"modern day"` `"Victorian London"` `"feudal Japan"`) |
| `--tts` | `elevenlabs` `openai` | `elevenlabs` | Text-to-speech provider |
| `--platforms` | `youtube` `tiktok` (space-separated) | both | Platforms to publish after approval |
| `--prompt` | Any string in quotes | _(random)_ | Seed theme or story direction |
| `--resume` | Run ID e.g. `20260310_152337` | _(none)_ | Resume a failed run, skipping completed steps |
| `--schedule` | _(optional EST time)_ | _(off)_ | Schedule publish. Bare flag → next available default slot. Optional value pins a specific time (e.g. `--schedule 17` or `--schedule 22:30`) |
| `--character` | Any string in quotes | _(none)_ | Character notes for the protagonist (e.g. `"Black man in his 50s"` `"elderly East Asian woman"` `"teenage Latino boy"`) |
| `--series` | Any string in quotes | _(none)_ | Assign to a named series. Auto-creates the series on first use; increments chapter number automatically (e.g. `--series "The Lighthouse Keeper"`) |
| `--chapter` | Integer | _(auto)_ | Override chapter number when using `--series` or `--assign-series` |
| `--assign-series` | Any string in quotes | _(none)_ | Retroactively assign an existing run to a series. Requires `--run-id`. No pipeline re-run. |
| `--run-id` | Run ID e.g. `20260310_152337` | _(none)_ | Run ID to use with `--assign-series` |
| `--script` | Path to a `.txt` file | _(none)_ | Provide a pre-written narration script. Skips story generation; Claude generates title and scene descriptions from your text. |
| `--style` | `lyrical` `sparse` `urgent` `mythic` `intimate` | `lyrical` | Prose writing style. Controls sentence rhythm and word choice — not structure. |

---

## Mode Comparison

| Mode | Cost/video | Motion | Speed | Notes |
|------|-----------|--------|-------|-------|
| `ken-burns` | ~$0.05 | Pan/zoom on stills | Fast (~2 min) | Most reliable, great for narration-heavy content |
| `kling` | ~$1.26 (7 × $0.14 + 1 × $0.28) | Real AI motion | Slow (~8 min) | Best quality motion, preferred mode |
| `ai-video` | ~$3–12 (RunwayML) | Real AI motion | Slow + rate limits | Requires separate RunwayML credits |

---

## Common Commands

### My usual command
```
python main.py --schedule --prompt "..."
```

### Standard run (recommended)
```
python main.py --mode ken-burns
```

### With a specific story direction
```
python main.py --mode ken-burns --prompt "a teacher who finds a letter from a student she forgot"
```

### Higher quality story (Opus model)
```
python main.py --model opus
```

### Horror story
```
python main.py --genre horror
```

### Specify character details (gender, race, age — single or multiple)
```
python main.py --character "Black man in his 50s"
python main.py --character "elderly East Asian woman" --genre inspirational
python main.py --character "teenage Latino boy" --prompt "a boy who finds his grandfather's journal"
python main.py --character "a married couple in their 40s"
python main.py --character "two sisters, one in her 20s and one a teenager" --genre inspirational
python main.py --character "an elderly man and his young granddaughter"
```

### Romance story set in a specific era
```
python main.py --genre romance --setting "1920s Paris"
```

### Fantasy with a specific setting
```
python main.py --genre fantasy --setting "feudal Japan"
```

### AI video mode (higher quality motion, slower + costs more)
```
python main.py --mode kling
```

### Resume a failed run (replace RUN_ID with the timestamp from output/stories/)
```
python main.py --resume 20260310_161528
```

### Publish to YouTube only
```
python main.py --mode ken-burns --platforms youtube
```

### Publish to TikTok only
```
python main.py --mode ken-burns --platforms tiktok
```

### Use OpenAI TTS instead of ElevenLabs
```
python main.py --mode ken-burns --tts openai
```

### Schedule publish at peak time instead of immediately
```
python main.py --mode ken-burns --schedule
```

---

## Scheduled Publishing

By default, videos publish to YouTube and TikTok **immediately** after you approve them in Discord.

Add `--schedule` to hold the publish until a specific time instead.

### Auto mode (bare `--schedule`)
Uses the next unclaimed default slot — **1pm EST** or **8pm EST** daily. If you run two videos back-to-back both with `--schedule`, the first claims 1pm and the second automatically queues to 8pm. A registry file (`output/schedule_registry.json`) tracks which slots are taken.

```
python main.py --mode kling --schedule
python main.py --mode kling --schedule   # → queues to the next slot automatically
```

### Pin a specific time (`--schedule HH` or `--schedule HH:MM`)
Schedules at the exact EST time you specify, today or tomorrow if the time has already passed.

```
python main.py --mode kling --schedule 9       # → 9:00am EST
python main.py --mode kling --schedule 17      # → 5:00pm EST
python main.py --mode kling --schedule 22:30   # → 10:30pm EST
```

The video uploads to YouTube/TikTok straight away (so upload time doesn't count against you), but stays private/scheduled until the time hits. Verify in YouTube Studio or TikTok Creator Center after the run.

---

## Series / Chapter System

### Start a new series (first episode)
```
python main.py --series "The Lighthouse Keeper" --genre inspirational
```
Creates the series in `output/series_registry.json`, prefixes the title as `"The Lighthouse Keeper | Chapter 1: ..."`, creates a YouTube playlist, and adds the video to it.

### Add the next chapter
```
python main.py --series "The Lighthouse Keeper"
```
Auto-increments the chapter. Claude receives prior episode summaries and character descriptors as context so it continues the story arc.

### Override chapter number
```
python main.py --series "The Lighthouse Keeper" --chapter 3
```

### Retroactively assign an existing run to a series
```
python main.py --assign-series "The Lighthouse Keeper" --run-id 20260310_152337
```
Registers the existing run in the series, adds the video to the YouTube playlist (creates it if new). No re-run of the pipeline.

### Retroactively assign with specific chapter
```
python main.py --assign-series "The Lighthouse Keeper" --run-id 20260310_152337 --chapter 1
```

---

### Platform notes

| Platform | Automation | Manual step |
|----------|-----------|-------------|
| YouTube | Playlist created and managed automatically | None |
| TikTok | Chapter + series name included in caption; `#SeriesName` hashtag added | Create a Playlist in TikTok Creator Center and add each video manually |
| Instagram | Chapter + series name included in caption; `#SeriesName` hashtag added | None required (hashtags handle discoverability) |

**YouTube re-auth note:** Adding playlist support required an expanded OAuth scope. If you were already authenticated, delete `output/youtube_token.json` and run the pipeline once to re-authenticate via browser. This is a one-time step.

---

## Writing Styles (--style)

Controls sentence rhythm and word choice — structure (hook → escalation → loop) stays the same.

| Style | Voice | Best for |
|-------|-------|----------|
| `lyrical` | Flowing, sensory, image-rich *(default)* | Fantasy, romance, inspirational |
| `sparse` | Short declarative, minimal adjectives, silence does the work | Horror, inspirational |
| `urgent` | Present tense, kinetic, verb-driven | Horror, sci-fi, thriller |
| `mythic` | Fable/oral tradition, deliberate repetition, ancient cadence | Fantasy, inspirational |
| `intimate` | Confessional, second-person or close third, speaks directly to the viewer | Romance, inspirational |

```
python main.py --style sparse --genre horror
python main.py --style mythic --genre fantasy --setting "ancient Greece"
python main.py --style urgent --genre sci-fi
python main.py --style intimate --genre romance --prompt "a letter written and never sent"
python main.py --style sparse --prompt "a janitor who finds a lost child's drawing every week for a year"
```

---

## Custom Script (--script)

Write your own narration and feed it straight into the pipeline. Claude only generates the title and scene descriptions — your words go to ElevenLabs unchanged.

### Check word count before running
```
python check_script.py my_script.txt
python check_script.py "C:\Users\patri\Desktop\my_script.txt"
```

Output:
```
File      : my_script.txt
Words     : 138
Duration  : ~50s  (0.84 min)
Status    : GOOD       — within ideal range (40–55s)

Reference : 40s = ~110 words | 55s = ~151 words | 60s = ~165 words
```

| Range | Words | Notes |
|-------|-------|-------|
| Too short | < 110 | Video will feel sparse |
| Ideal | 110–151 | 40–55s, sweet spot |
| OK | 151–165 | Up to 60s, still within Shorts limit |
| Too long | > 165 | Exceeds 60s, bumped out of YouTube Shorts |

### Run with a custom script
```
python main.py --script my_script.txt
python main.py --script my_script.txt --mode kling --genre horror
python main.py --script "C:\Users\patri\Desktop\my_script.txt" --schedule
```

---

## Story Prompt Ideas

These work well as `--prompt` values:

**Inspirational**
- `"a janitor who secretly pays for students' lunches for years without anyone knowing"`
- `"an old man who plants trees he will never see grow"`
- `"two strangers stuck in an elevator who realise they've been connected for years"`
- `"a nurse who recognises a patient she once helped as a child"`
- `"a homeless man who returns a lost wallet — and what happens next"`
- `"a child who writes letters to a soldier they've never met"`
- `"a woman who finds her late mother's unfinished painting"`

**Horror**
- `"a man who keeps waking up one day earlier than the day before"`
- `"a woman who starts receiving texts from her own number"`
- `"a child's imaginary friend who knows things they shouldn't"`
- `"a house that is slightly different every time you come home"`

**Fantasy**
- `"the last keeper of a dying star"`
- `"a village that trades memories instead of money"`
- `"a cartographer who maps places that don't exist yet"`

**Sci-Fi**
- `"the last archivist of human dreams before the upload"`
- `"a technician who maintains the simulation and starts to doubt it"`
- `"two colonists on opposite ends of a generation ship who fall in love via radio"`

**Romance**
- `"two people who keep sitting at the same table in a library without ever speaking"`
- `"a letter written and never sent — found thirty years later"`
- `"a man who falls in love with the woman in the photograph his grandfather kept"`
- `"two neighbours who have argued for years and finally share a meal"`

---

## Output Locations

| File | Location |
|------|----------|
| Run metadata (JSON) | `output/stories/<run_id>_run.json` |
| Scene images | `output/images/<run_id>/scene_01.png` … |
| Narration audio | `output/audio/<run_id>_narration_elevenlabs.mp3` |
| Final video | `output/final/<run_id>_kling.mp4` |
| Instagram caption | `output/captions/<run_id>_instagram.txt` |
| Full pipeline log | `output/pipeline.log` |

---

## Troubleshooting

**Pipeline crashed mid-run?**
Find the run ID in `output/stories/` and resume:
```
python main.py --resume <run_id>
```

**Images generated but video step failed?**
The resume system will skip image + audio generation and go straight to video.

**Discord review timed out?**
The run will be marked rejected. Re-run with `--resume` to regenerate from video step onward — or approve manually by editing `"approved": false` to `true` in the run JSON and re-running.
