"""Script generator — creates production-ready Minecraft Short concepts.

Given a classified trending video, the IdeaGenerator prompts Deepseek
to produce a modified clone: same viral mechanism, different mob / skin /
setting.  Each script includes scene timing, required mods, exact
commands, and a step-by-step shooting guide.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List


@dataclass
class VideoScript:
    """Complete production script for one Minecraft Short."""
    original_video_id: str = ""
    original_title: str = ""
    title: str = ""
    hook_type: str = ""
    duration_seconds: int = 15
    concept: str = ""
    scene_script: str = ""
    production_guide: str = ""
    mods_required: List[str] = field(default_factory=list)
    command_blocks: List[str] = field(default_factory=list)
    camera_setup: str = ""
    shader_pack: str = ""
    raw_output: str = ""


class IdeaGenerator:
    """Produces video scripts by cloning trending ideas through Deepseek."""

    def __init__(self):
        from src.deepseek_analyzer import DeepseekAnalyzer
        self.ai = DeepseekAnalyzer()

    # ------------------------------------------------------------------
    # field extraction helper
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_field(tag: str, raw: str) -> str:
        """Pull a labelled value out of the AI's free-text response.

        Matches ``TAG: value`` (optionally surrounded by **bold** markers)
        until the next all-caps tag or a Markdown heading.
        """
        pattern = rf'{tag}\s*\*?\*?\s*:\s*\*?\*?(.+?)(?:\n[A-Z_]{2,}|\n##|\Z)'
        match = re.search(pattern, raw, re.DOTALL | re.IGNORECASE)
        if not match:
            return ""
        # strip any lingering **bold** characters
        return re.sub(r'\*+', '', match.group(1)).strip()

    # ------------------------------------------------------------------
    # script generation
    # ------------------------------------------------------------------

    def generate_script_from_video(self, video_analysis) -> VideoScript:
        """Generate a clone script from one trending video analysis."""

        v = video_analysis.video_info

        prompt = SCRIPT_PROMPT_TEMPLATE.format(
            original_title=v.title,
            hook=video_analysis.hook_type,
            format=video_analysis.format_style,
            theme=video_analysis.theme,
            views=v.views,
            why=video_analysis.why_viral[:300],
        )
        raw = self.ai._post(prompt, max_tokens=4000, temperature=0.9)

        # parse duration from text
        duration_str = self._extract_field("DURATION", raw)
        duration = 15
        try:
            nums = [int(s) for s in duration_str.split() if s.isdigit()]
            if nums:
                duration = max(10, min(60, nums[0]))
        except (ValueError, TypeError):
            pass

        # mod list
        mods_raw = self._extract_field("MODS_REQUIRED", raw)
        mods = (
            [m.strip().strip("-* ") for m in mods_raw.split(",")
             if m.strip() and "none" not in m.strip().lower()]
            if mods_raw else []
        )

        # Minecraft commands
        cmds_raw = self._extract_field("COMMANDS", raw)
        commands = (
            [c.strip() for c in cmds_raw.split("\n")
             if c.strip() and "/" in c]
            if cmds_raw else []
        )

        shader = self._extract_field("SHADER_PACK", raw) or "None"
        camera = self._extract_field("CAMERA_SETUP", raw) or "Replay Mod"

        full_script = (
            f"## CONCEPT\n"
            f"{self._extract_field('CONCEPT', raw)}\n\n"
            f"## FULL SCENE SCRIPT\n"
            f"{self._extract_field('SCENE_SCRIPT', raw)}\n\n"
            f"## PRODUCTION GUIDE\n"
            f"{self._extract_field('PRODUCTION_GUIDE', raw)}\n"
        )

        return VideoScript(
            original_video_id=video_analysis.video_id,
            original_title=v.title,
            title=self._extract_field("TITLE", raw),
            hook_type=video_analysis.hook_type,
            duration_seconds=duration,
            concept=self._extract_field("CONCEPT", raw),
            scene_script=full_script,
            production_guide=self._extract_field("PRODUCTION_GUIDE", raw),
            mods_required=mods,
            command_blocks=commands,
            camera_setup=camera,
            shader_pack=shader,
            raw_output=raw,
        )

    def generate_multiple_scripts(self, video_analyses: list,
                                   count=5) -> List[VideoScript]:
        """Generate *count* scripts from the best solo-friendly videos."""
        candidates = sorted(
            [v for v in video_analyses if v.solo_friendly and v.why_viral],
            key=lambda v: (
                v.profit_potential == "HIGH",
                int(v.video_info.views or 0),
            ),
            reverse=True,
        )
        scripts: List[VideoScript] = []
        for video in candidates[:count]:
            try:
                scripts.append(self.generate_script_from_video(video))
            except Exception as exc:
                log_warning(f"Script generation failed for "
                            f"{video.video_info.title}: {exc}")
        return scripts

    # ------------------------------------------------------------------
    # SEO metadata
    # ------------------------------------------------------------------

    def generate_seo_metadata(self, video_title: str, script: str,
                               trending_keywords: str) -> dict:
        """Ask Deepseek to produce a title, description, and tags."""
        prompt = SEO_PROMPT_TEMPLATE.format(
            title=video_title,
            script=script[:300],
            keywords=trending_keywords,
        )
        raw = self.ai._post(prompt, max_tokens=800, temperature=0.5)

        return {
            "title": (self._extract_field("TITLE", raw)
                      or video_title[:80]),
            "description": self._extract_field("DESCRIPTION", raw) or "",
            "tags": (self._extract_field("TAGS", raw)
                     or "minecraft,shorts"),
        }


# ------------------------------------------------------------------
# prompt templates
# ------------------------------------------------------------------

SCRIPT_PROMPT_TEMPLATE = """You are a viral Minecraft Shorts producer. \
You just analyzed a trending video. Now create a closely-similar but \
legally distinct video concept that captures the SAME viral idea with \
a creative twist.

ORIGINAL VIRAL VIDEO:
- Title: {original_title}
- Hook: {hook}
- Format: {format}
- Theme: {theme}
- Views: {views}
- Why it worked: {why}

YOUR TASK: Create a NEW Minecraft Short that captures the IDENTICAL \
viral mechanism but:
- Change the mob / character / setting slightly
- Keep the same hook type, pacing, and structure
- Must be solo-player doable (single player)
- 15-60 seconds, no voiceover, pure visual humour
- Minecraft version 1.20+ vanilla with optional shaders

Respond in this EXACT format:

TITLE: [Catchy YouTube-optimised title, 60-80 chars, different from original]

HOOK_TYPE: [The attention grabber - same type as original]

DURATION: [15-60 seconds]

CONCEPT: [1 paragraph - what this video is and why it will go viral \
like the original]

SCENE_SCRIPT:
[0-3s] - [camera angle] - [exact action description]
[3-6s] - [camera angle] - [exact action description]
[6-9s] - [camera angle] - [exact action description]
[9-12s] - [camera angle] - [exact action description]
[12-15s] - [camera angle] - [exact action description]

PRODUCTION_GUIDE:
MODS_REQUIRED: [comma-separated list or "None - vanilla"]
SHADER_PACK: [specific shader name or "None"]
RESOURCE_PACKS: [specific packs or "None"]
GAME_VERSION: [1.20 or 1.21]
GAME_MODE: [Creative / Survival]
DIFFICULTY: [Peaceful / Easy]
MAP_TYPE: [Flat world / Default generation]
COMMANDS:
/give @p minecraft:...
/summon minecraft:...
[exact commands needed, one per line]

SHOOTING_GUIDE:
STEP_1: [first setup step]
STEP_2: [second setup step]
STEP_3: [third setup step]
STEP_4: [recording step]
STEP_5: [editing step]

CAMERA_SETUP: [FOV, smooth camera method, Replay Mod settings]

HOOK_STRATEGY: [why the first 2 seconds stop the scroll]

LOOP_STRATEGY: [how ending loops back to beginning]

TAGS: [10-15 trending tags, comma separated]

DESCRIPTION: [YouTube description with hashtags, 200 chars]
"""

SEO_PROMPT_TEMPLATE = """You are a YouTube SEO expert. Generate \
optimised metadata for this Minecraft Short:

VIDEO CONCEPT: {title}
SCRIPT INFO: {script}
TRENDING KEYWORDS: {keywords}

Respond exactly:

TITLE: [One SEO-optimised title, max 80 chars]

DESCRIPTION: [Full description with hashtags: #minecraft #shorts]

TAGS: [comma separated, max 15 tags]
"""


def log_warning(msg: str):
    """Best-effort warning log (disk errors are silently ignored)."""
    try:
        output_dir = Path(__file__).parent.parent / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        with open(output_dir / "warnings.log", "a",
                  encoding="utf-8") as handle:
            stamp = datetime.now().strftime("%H:%M:%S")
            handle.write(f"[{stamp}] {msg}\n")
    except OSError:
        pass
