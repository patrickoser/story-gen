"""
reviewer.py — Discord bot for content review before publishing.

Sends the generated video + caption to a private Discord channel
with Approve and Reject buttons. Blocks until the user interacts.

On Approve: returns True so the caller can publish
On Reject:  returns False so the caller can exit cleanly
"""
import asyncio
import os
import subprocess
import tempfile
from pathlib import Path

import discord
from discord import app_commands
from discord.ui import View, Button

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import DISCORD_BOT_TOKEN, DISCORD_REVIEW_CHANNEL_ID
from shared.logger import get_logger

log = get_logger("reviewer")

# Discord bots reliably upload up to ~8MB on non-boosted servers
_MAX_UPLOAD_BYTES = 8 * 1024 * 1024


def _make_preview(video_path: Path) -> Path:
    """Re-encode video at lower bitrate/resolution for Discord upload."""
    tmp = tempfile.NamedTemporaryFile(suffix="_preview.mp4", delete=False)
    tmp.close()
    preview_path = Path(tmp.name)
    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vf", "scale=540:960",
        "-c:v", "libx264", "-crf", "30", "-preset", "fast",
        "-c:a", "aac", "-b:a", "96k",
        str(preview_path),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return preview_path


def _get_duration(video_path: Path) -> float:
    """Return video duration in seconds via ffprobe."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True,
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


class _ReviewView(View):
    """A Discord View with Approve and Reject buttons."""

    def __init__(self):
        super().__init__(timeout=3600)  # 1 hour timeout
        self.approved: bool | None = None
        self._event = asyncio.Event()

    @discord.ui.button(label="✓ Approve & Post", style=discord.ButtonStyle.success, custom_id="approve")
    async def approve_button(self, interaction: discord.Interaction, button: Button):
        self.approved = True
        await interaction.response.send_message("✅ Approved! Posting to Instagram...", ephemeral=True)
        self._event.set()
        self.stop()

    @discord.ui.button(label="✗ Reject", style=discord.ButtonStyle.danger, custom_id="reject")
    async def reject_button(self, interaction: discord.Interaction, button: Button):
        self.approved = False
        await interaction.response.send_message(
            "❌ Rejected. Video has been saved to output/final/ for manual use.", ephemeral=True
        )
        self._event.set()
        self.stop()

    async def wait_for_response(self) -> bool:
        """Block until a button is pressed or timeout expires."""
        await self._event.wait()
        return self.approved is True


class _ReviewBot(discord.Client):
    def __init__(self, video_path: Path, caption: str, story_title: str):
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.video_path = video_path
        self.caption = caption
        self.story_title = story_title
        self.approved: bool | None = None
        self._review_done = asyncio.Event()
        self._sent = False

    async def on_ready(self):
        if self._sent:
            return
        self._sent = True
        log.info(f"Discord bot connected as {self.user}")
        try:
            channel = await self.fetch_channel(DISCORD_REVIEW_CHANNEL_ID)
        except Exception as e:
            log.error(f"Could not fetch Discord channel ID {DISCORD_REVIEW_CHANNEL_ID}: {e}")
            self.approved = False
            self._review_done.set()
            await self.close()
            return

        try:
            await self._send_review(channel)
        except Exception as e:
            log.error(f"Failed to send review message: {e}", exc_info=True)
            self.approved = False
            self._review_done.set()
            await self.close()

    async def _send_review(self, channel: discord.TextChannel):
        view = _ReviewView()

        duration = _get_duration(self.video_path)
        duration_str = f"{duration:.0f}s" if duration > 0 else "unknown"

        embed = discord.Embed(
            title=f"📹 Review: {self.story_title}",
            description=(
                "**Caption:**\n"
                f"```\n{self.caption}\n```\n"
                f"⏱️ **Full video: {duration_str}** — Discord preview may cut off early. "
                "Download the file to watch in full before approving.\n\n"
                "React below to approve or reject this post."
            ),
            color=discord.Color.blurple(),
        )

        video_size = self.video_path.stat().st_size

        # Use preview if file exceeds Discord's reliable upload limit
        upload_path = self.video_path
        if video_size > _MAX_UPLOAD_BYTES:
            log.info(f"Video {video_size / 1024 / 1024:.1f}MB — creating compressed preview for Discord...")
            upload_path = _make_preview(self.video_path)

        sent = False
        try:
            file = discord.File(str(upload_path), filename=upload_path.name)
            await channel.send(embed=embed, file=file, view=view)
            sent = True
        except discord.HTTPException as e:
            log.warning(f"File upload failed ({e}) — falling back to path-only message")

        if not sent:
            embed.add_field(
                name="⚠️ Video not attached",
                value=f"Open manually: `{self.video_path}`",
                inline=False,
            )
            await channel.send(embed=embed, view=view)

        log.info(f"Review message sent to Discord channel {channel.id}. Waiting for approval...")

        self.approved = await view.wait_for_response()
        self._review_done.set()
        await self.close()


def send_for_review(video_path: Path, caption: str, story_title: str) -> bool:
    """
    Send the video + caption to Discord for review and wait for the user's decision.

    Args:
        video_path: Path to the final MP4 file
        caption: Instagram caption text
        story_title: Story title for the embed header

    Returns:
        True if approved, False if rejected or timed out
    """
    log.info("Starting Discord review bot...")
    bot = _ReviewBot(video_path, caption, story_title)

    bot.run(DISCORD_BOT_TOKEN, log_handler=None)

    approved = bot.approved
    if approved is None:
        log.warning("Review timed out or was inconclusive — treating as rejected")
        return False

    return approved
