# Future Upgrades

## 1. Increase Video Duration (Target: 55–58s)

**Status:** Tabled — low risk, high value

**Problem:** Videos currently land at 40–48s due to story word count target (~108 words) being
too conservative. Ideal duration is 55–58s — long enough to feel substantial, safely under
YouTube Shorts' 60s limit.

**Solution:** Bump `TARGET_STORY_WORDS` in `shared/config.py`:
```python
# Change:
TARGET_DURATION_SEC: int = 50
# To:
TARGET_DURATION_SEC: int = 55
```
This cascades automatically — `TARGET_STORY_WORDS = int(55/60 * 130)` → ~120 words.
The story prompt already includes the word count and duration target so Claude adjusts automatically.

**Risk:** Low. Only risk is occasionally hitting the 60s YouTube Shorts ceiling if Claude
overshoots. Can mitigate by keeping target at 55s (5s buffer) and monitoring.

**Files to change:** `shared/config.py` (one line)

---

## 2. True Character Consistency via Reference Image (IP-Adapter)

**Status:** Tabled — high value for Kling mode

**Problem:** Even with repeated text descriptors in scene prompts, Flux 2 and Kling generate each scene independently with no memory of previous outputs. Characters shift in face shape, skin tone, and exact features between scenes, breaking immersion.

**Root cause:** Text prompts reduce drift but can't guarantee pixel-level consistency — that requires a visual reference.

**Solution:** Generate a "character sheet" image first, then pass it as a reference for all subsequent scene images:

1. After story gen, extract character descriptions from the scenes
2. Generate one reference image per main character (full body, neutral pose, clear face)
3. Pass the reference image URL via IP-Adapter or style reference parameter when generating each scene image
4. fal.ai supports this via `fal-ai/flux/dev` with `ip_adapter_image` input or `fal-ai/flux-lora` with a character LoRA

**Approximate implementation:**
- Add `_generate_character_sheet(character_description, genre, run_id)` to `image_gen.py`
- Pass `reference_image_url` into `_generate_one()` alongside the scene prompt
- No changes needed to voice, video, or publish steps

**Cost:** +1 Flux image per character (~$0.003) — negligible

**Files to change:** `workflow_short_story/image_gen.py`, `workflow_short_story/story_gen.py` (add character extraction to JSON output)

---

## 3. Loop-Back Ending (Remove CTA, Loop Video Seamlessly)

**Status:** Done

**Problem:** The CTA ("Follow for more stories") at the end of the video is a hard stop. It breaks immersion and signals the content is over, reducing replays. YouTube and TikTok algorithms reward high replay rates.

**Concept:** Remove the CTA overlay entirely and instead write the story so the final line loops back into the opening hook, creating a seamless loop. Example:
- Hook (0–3s overlay): *"The wizard told me I had 10 minutes left to live."*
- Story ending: *"Then the wizard checked his watch again…"*

The viewer reaches the end and the video starts over — this time they catch things they missed.

**Implementation:**
1. Remove CTA overlay logic from `video_assembler.py` and `kling_gen.py`
2. Add a `loop_line` field to the story JSON (story_gen.py) — the final sentence, written to echo the hook
3. Instruct Claude to write the `loop_line` so it lands on the hook_line's imagery or question
4. The `loop_line` replaces the last sentence of `story_text` in the narration

**Files to change:** `workflow_short_story/story_gen.py`, `workflow_short_story/video_assembler.py`, `workflow_short_story/kling_gen.py`

---

## 4. Open Loop Hook Structure

**Status:** Done

**Problem:** Hook lines are currently written as emotional statements or premise reveals. Open loop hooks are more powerful: they introduce a mystery or strange event that the viewer must watch to resolve.

**Concept:** Reframe the hook as the *start of an unresolved question*, not a summary. The story then answers (or deepens) that question.

**Examples:**
- Weak: *"She gave everything. For a stranger."*
- Strong open loop: *"She only needed one more minute. The clock said she had none."*

**Implementation:** Update `_HOOK_GUIDANCE` and `_SYSTEM_PROMPT` in `story_gen.py` to specifically instruct Claude to:
1. Open with a mystery or strange event (not a conclusion)
2. Write the first scene to deepen the mystery, not explain it
3. Use the hook_line as a question the story answers by its final line

**Files to change:** `workflow_short_story/story_gen.py`

---
