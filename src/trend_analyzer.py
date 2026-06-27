"""Core pipeline: search, classify, and aggregate trending Minecraft videos.

This module handles the full lifecycle:
    1. Search YouTube for recently-popular videos (last 7 days)
    2. Classify each with Deepseek AI (hook, format, theme, etc.)
    3. Normalize and aggregate results into a TrendReport

Exports
-------
* TrendAnalyzer   — main orchestrator
* TrendReport     — aggregated result container
* VideoAnalysis   — per-video classification
* format_views / format_likes — human-readable number helpers
"""

from __future__ import annotations

import time
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import List

from src.config import load_config
from src.deepseek_analyzer import DeepseekAnalyzer
from src.youtube_client import YouTubeClient

# ------------------------------------------------------------------
# data containers
# ------------------------------------------------------------------


@dataclass
class VideoInfo:
    """Raw metadata for one YouTube video."""
    id: str
    title: str
    channel: str
    views: str = ""
    likes: str = ""
    description: str = ""
    published_at: str = ""


@dataclass
class Comment:
    """Single top-level comment with author and like count."""
    author: str
    text: str
    like_count: int = 0


@dataclass
class VideoAnalysis:
    """Classification result for one trending video."""
    video_id: str
    video_info: VideoInfo
    hook_type: str = ""
    format_style: str = ""
    theme: str = ""
    humor_style: str = ""
    why_viral: str = ""
    solo_friendly: bool = False
    profit_potential: str = ""
    comments: list = field(default_factory=list)
    raw_analysis: str = ""
    error: str = ""


@dataclass
class TrendReport:
    """Aggregated insights from a batch of analyzed videos."""
    total_videos_analyzed: int = 0
    trending_hooks: List[str] = field(default_factory=list)
    trending_formats: List[str] = field(default_factory=list)
    trending_themes: List[str] = field(default_factory=list)
    hot_ideas: List[str] = field(default_factory=list)
    avg_views: str = ""
    top_video: str = ""
    actionable_insights: List[str] = field(default_factory=list)
    video_analyses: List[VideoAnalysis] = field(default_factory=list)


# ------------------------------------------------------------------
# official / brand channel filtering
# ------------------------------------------------------------------

_OFFICIAL_KEYWORDS = (
    "minecraft", "mojang", "xbox", "microsoft",
    "nintendo", "sony", "playstation", "official",
)


def is_official_channel(channel_name: str) -> bool:
    """Return True if the channel name matches a known corporate account."""
    if not channel_name:
        return False
    name_lower = channel_name.lower()
    return any(keyword in name_lower for keyword in _OFFICIAL_KEYWORDS)


# ------------------------------------------------------------------
# debug / development logging
# ------------------------------------------------------------------

def log_debug(message: str):
    """Append a timestamped line to output/debug.log (best-effort)."""
    try:
        output_dir = Path(__file__).parent.parent / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        log_path = output_dir / "debug.log"
        with open(log_path, "a", encoding="utf-8") as handle:
            stamp = datetime.now().strftime("%H:%M:%S")
            handle.write(f"[{stamp}] {message}\n")
    except OSError:
        pass  # disk full or read-only filesystem - not recoverable


# ------------------------------------------------------------------
# AI response parsing & normalisation
# ------------------------------------------------------------------


def parse_analysis_response(text: str) -> dict:
    """Extract classification fields from the Deepseek text response.

    The AI may return content with bullet points, markdown bold, or
    varying capitalisation.  We clean the line, strip prefixes, and
    match against known field aliases.
    """
    if not text:
        return {}

    result = {}
    # maps every possible spelling/capitalisation to a canonical key
    FIELD_ALIASES = {
        "hook_type": "hook_type",
        "hook": "hook_type",
        "format_style": "format_style",
        "format": "format_style",
        "theme": "theme",
        "category": "theme",
        "humor_style": "humor_style",
        "humor": "humor_style",
        "why_viral": "why_viral",
        "viral_reason": "why_viral",
        "solo_friendly": "solo_friendly",
        "solo": "solo_friendly",
        "profit_potential": "profit_potential",
        "profit": "profit_potential",
        "video_analysis": "video_analysis",
    }

    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue

        # remove common prefixes: " - * # "
        cleaned = re.sub(r'^[\s\-*#]+', '', line).strip()

        if ":" in cleaned:
            key, val = cleaned.split(":", 1)
            # strip any remaining **bold** markers
            key = re.sub(r'\*+', '', key).strip().lower().replace(" ", "_")
            val = val.strip()

            mapped = FIELD_ALIASES.get(key)
            if mapped and mapped not in result:
                result[mapped] = val
                continue

        # also catch **KEY**: value (markdown bold)
        match = re.match(r'\*\*([^*]+)\*\*\s*:\s*(.+)', line)
        if match:
            key = match.group(1).strip().lower().replace(" ", "_")
            val = match.group(2).strip()
            mapped = FIELD_ALIASES.get(key)
            if mapped and mapped not in result:
                result[mapped] = val

    result.setdefault("hook_type", "")
    result.setdefault("format_style", "")
    result.setdefault("theme", "")
    result.setdefault("humor_style", "")
    result.setdefault("why_viral", "")
    result.setdefault("solo_friendly", "NO")
    result.setdefault("profit_potential", "MEDIUM")
    result.setdefault("video_analysis", "")
    return result


def normalize_analysis(parsed: dict) -> dict:
    """Collapse AI-variant labels into canonical categories.

    e.g. "Short (YouTube Shorts)" and "Short loop" both become "Short".
    This makes aggregation work correctly.
    """

    def _norm(field: str, value: str) -> str:
        v = value.strip().lower()
        if not v or v == "unknown":
            return value.strip()

        if field == "format_style":
            if "short" in v:
                return "Short"
            if "long" in v:
                return "Long"
            if "compilation" in v:
                return "Compilation"
            if "series" in v:
                return "Series"
            if "animation" in v:
                return "Animated"
            return value.strip()

        if field == "hook_type":
            if any(k in v for k in ("jump", "scare", "jumpscare")):
                return "Jump scare"
            if any(k in v for k in ("extreme", "numbers", "million")):
                return "Extreme numbers"
            if any(k in v for k in ("absurd", "absurdity")):
                return "Absurdity"
            if any(k in v for k in ("nostalgia", "throwback", "memory")):
                return "Nostalgia"
            if any(k in v for k in ("surprise", "reveal", "loop")):
                return "Surprise reveal"
            if any(k in v for k in ("competition", "vs", "versus")):
                return "Competition"
            if any(k in v for k in ("visual", "contrast", "realistic")):
                return "Visual contrast"
            if any(k in v for k in ("story", "skit", "scripted")):
                return "Story/Skit"
            if any(k in v for k in ("skill", "parkour", "display")):
                return "Skill display"
            if any(k in v for k in ("meme", "edit")):
                return "Meme/Edit"
            return value.strip()

        if field == "theme":
            if any(k in v for k in ("rtx", "realistic", "shader")):
                return "RTX realism"
            if any(k in v for k in ("animation", "animated")):
                return "Animation"
            if any(k in v for k in ("manhunt", "chase")):
                return "Manhunt"
            if any(k in v for k in ("mob", "villager", "creeper", "golem")):
                return "Mob behavior"
            if any(k in v for k in ("parkour", "inventory")):
                return "Parkour"
            if any(k in v for k in ("nostalgia", "childhood")):
                return "Nostalgia"
            if any(k in v for k in ("horror", "scary")):
                return "Horror"
            if any(k in v for k in ("experiment", "tnt", "destruction")):
                return "Destruction"
            return value.strip()

        return value.strip()

    return {
        "hook_type": _norm("hook_type", parsed.get("hook_type", "")),
        "format_style": _norm("format_style", parsed.get("format_style", "")),
        "theme": _norm("theme", parsed.get("theme", "")),
        "humor_style": parsed.get("humor_style", ""),
        "why_viral": parsed.get("why_viral", ""),
        "solo_friendly": parsed.get("solo_friendly", "NO"),
        "profit_potential": parsed.get("profit_potential", "MEDIUM"),
    }


# ------------------------------------------------------------------
# keyword-based fallback classifier
# ------------------------------------------------------------------

def classify_with_heuristics(title: str, comments=None) -> dict:
    """Guess hook / format / theme purely from the video title.

    Used as a safety net when the AI call fails or returns
    unparseable output.  Not as accurate, but ensures every
    video contributes to the trend report.
    """
    t = title.lower()

    # ── theme detection ──────────────────────────────────────
    theme = "Minecraft misc"
    for keywords, label in THEME_RULES:
        if any(kw in t for kw in keywords):
            theme = label
            break

    # ── hook detection ──────────────────────────────────────
    hook = "Unknown"
    for keywords, label in HOOK_RULES:
        if any(kw in t for kw in keywords):
            hook = label
            break

    # ── format detection ─────────────────────────────────────
    if "#shorts" in t or "short" in t:
        fmt = "Short"
    elif "animation" in t:
        fmt = "Animated Short"
    elif "edit" in t:
        fmt = "Music Edit"
    elif "experiment" in t or "part" in t:
        fmt = "Series"
    else:
        fmt = "Short"

    # ── solo / profit heuristics ─────────────────────────────
    solo = "YES" if "animation" not in t and any(
        kw in t for kw in ("rtx", "shorts", "tnt", "experiment", "moment")
    ) else "NO"

    # rough profit estimate based on comment engagement
    profit = "MEDIUM"
    if comments:
        try:
            top_like = max(
                (c.get("like_count", 0) for c in comments), default=0
            )
            profit = "HIGH" if top_like > 1000 else "MEDIUM"
        except (TypeError, ValueError):
            pass

    return {
        "hook_type": hook,
        "format_style": fmt,
        "theme": theme,
        "humor_style": "General",
        "why_viral": "High views suggest viral algorithmic boost",
        "solo_friendly": solo,
        "profit_potential": profit,
    }


# keyword → label rules for theme / hook detection
THEME_RULES = [
    (("rtx", "shader", "realistic"), "RTX realism"),
    (("manhunt", "chase", "vs", "hunt"), "Competition"),
    (("villager", "mod", "experiment"), "Mob behavior"),
    (("nostalgia", "old", "throwback"), "Nostalgia"),
    (("horror", "scary", "creepy", "jumpscare"), "Horror"),
    (("animation", "animated"), "Animation"),
    (("revenge", "trap", "owned"), "Prank/Revenge"),
    (("parkour", "jump"), "Parkour"),
    (("tnt", "explosion"), "Destruction"),
    (("ghast", "mob", "in real life"), "Real-life contrast"),
    (("catnap", "poppy", "furry"), "Cross-over meme"),
    (("wellerman", "edit", "sea shanty"), "Music edit"),
]

HOOK_RULES = [
    (("rtx", "shader", "realistic"), "Visual contrast"),
    (("manhunt", "chase", "vs", "hunt"), "Extreme stakes"),
    (("villager", "mod", "experiment"), "Absurdity"),
    (("nostalgia", "old", "throwback"), "Emotion"),
    (("horror", "scary", "creepy", "jumpscare"), "Jump scare"),
    (("animation", "animated"), "Storytelling"),
    (("revenge", "trap", "owned"), "Conflict"),
    (("parkour", "jump"), "Skill display"),
    (("tnt", "explosion"), "Spectacle"),
    (("ghast", "mob", "in real life"), "Visual contrast"),
]


# ------------------------------------------------------------------
# main orchestrator
# ------------------------------------------------------------------

class TrendAnalyzer:
    """Searches YouTube, classifies trending videos, and aggregates
    results into a TrendReport.

    Parameters
    ----------
    progress_callback : callable, optional
        Called with a status string on each step (for GUI status bars).
    """

    def __init__(self, progress_callback=None):
        self.progress_callback = progress_callback or (lambda msg: None)

    # ------------------------------------------------------------------
    # progress reporting
    # ------------------------------------------------------------------

    def update_progress(self, msg: str):
        """Forward a status message to the registered callback."""
        self.progress_callback(msg)

    # ------------------------------------------------------------------
    # search
    # ------------------------------------------------------------------

    def search_popular_videos(self, query="minecraft",
                               max_results=20) -> list:
        """Return up to *max_results* non-official videos from the last
        7 days, sorted by view count.
        """
        yt = YouTubeClient()
        seven_days_ago = (datetime.utcnow() - timedelta(days=7)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        all_items: list = []
        page_token = None

        while len(all_items) < max_results:
            batch = yt.search_videos(
                query=query,
                max_results=min(max_results * 2, 50),
                order="viewCount",
                page_token=page_token,
                published_after=seven_days_ago,
            )
            items = batch.get("items", [])
            if not items:
                break

            # skip brand / official channels
            filtered = [
                item for item in items
                if not is_official_channel(
                    item["snippet"].get("channelTitle", "")
                )
            ]
            all_items.extend(filtered)

            page_token = batch.get("nextPageToken")
            if not page_token:
                break

            time.sleep(0.3)  # gentle rate-limiting

        return all_items[:max_results]

    # ------------------------------------------------------------------
    # per-video analysis
    # ------------------------------------------------------------------

    def analyze_single_video(self, item: dict, index=0, total=0) -> VideoAnalysis:
        """Classify one video: fetch metadata + comments, send to
        Deepseek, parse and normalise the response."""

        video_id = item["id"]["videoId"]
        snippet = item["snippet"]
        title = snippet.get("title", "")

        # ── build basic info ──────────────────────────────────
        video_info = VideoInfo(
            id=video_id,
            title=title,
            channel=snippet.get("channelTitle", ""),
            description=snippet.get("description", ""),
            published_at=snippet.get("publishedAt", ""),
        )

        # fetch detailed stats
        try:
            yt = YouTubeClient()
            data = yt.get_video_details(video_id)
            stats = data["items"][0].get("statistics", {})
            video_info.views = stats.get("viewCount", "N/A")
            video_info.likes = stats.get("likeCount", "N/A")
        except Exception as exc:
            log_debug(f"[{video_id}] details error: {exc}")

        # fetch comments
        comments_data: list = []
        comments: list = []
        try:
            yt = YouTubeClient()
            comments_data = yt.get_comments(video_id, max_results=30)
            comments = [
                Comment(author=c.get("author", ""),
                        text=c.get("text", ""),
                        like_count=c.get("like_count", 0))
                for c in comments_data
            ]
        except Exception as exc:
            log_debug(f"[{video_id}] comments error: {exc}")

        # ── AI classification ─────────────────────────────────
        parsed = {}
        raw_result = ""
        try:
            analyzer = DeepseekAnalyzer()
            raw_result = analyzer.analyze_video_structured(
                video_info={
                    "title": title,
                    "channel": video_info.channel,
                    "views": video_info.views,
                    "likes": video_info.likes,
                    "description": video_info.description,
                },
                comments=comments_data,
            )
            log_debug(
                f"[{index + 1}/{total}] AI: {title[:50]}..."
            )
            log_debug(f"[{video_id}] RAW: {repr(raw_result[:300])}")

            parsed = normalize_analysis(parse_analysis_response(raw_result))
            log_debug(
                f"[{video_id}] PARSED: hook={parsed.get('hook_type')} "
                f"fmt={parsed.get('format_style')} "
                f"theme={parsed.get('theme')}"
            )
        except Exception as exc:
            log_debug(f"[{video_id}] AI error: {exc}")
            parsed = {}

        # ── fallback to heuristics if AI failed ───────────────
        if not parsed or not parsed.get("hook_type", "").strip():
            log_debug(f"[{video_id}] fallback to heuristics")
            parsed = normalize_analysis(
                classify_with_heuristics(title, comments_data)
            )
            raw_result = (
                "[HEURISTICS FALLBACK]\n"
                f"HOOK_TYPE: {parsed.get('hook_type', '')}\n"
                f"FORMAT_STYLE: {parsed.get('format_style', '')}\n"
                f"THEME: {parsed.get('theme', '')}"
            )

        return VideoAnalysis(
            video_id=video_id,
            video_info=video_info,
            hook_type=parsed.get("hook_type", "Unknown"),
            format_style=parsed.get("format_style", "Unknown"),
            theme=parsed.get("theme", "Unknown"),
            humor_style=parsed.get("humor_style", "Unknown"),
            why_viral=parsed.get("why_viral", ""),
            solo_friendly=str(parsed.get("solo_friendly", "NO")).upper().startswith("Y"),
            profit_potential=str(parsed.get("profit_potential", "MEDIUM")).upper(),
            comments=comments,
            raw_analysis=raw_result,
        )

    # ------------------------------------------------------------------
    # aggregation
    # ------------------------------------------------------------------

    def generate_trend_report(self,
                               video_analyses: List[VideoAnalysis]) -> TrendReport:
        """Count hook/format/theme frequencies and build a report."""
        hooks = [v.hook_type for v in video_analyses if v.hook_type
                 and v.hook_type != "Unknown"]
        formats = [v.format_style for v in video_analyses if v.format_style
                   and v.format_style != "Unknown"]
        themes = [v.theme for v in video_analyses if v.theme
                  and v.theme != "Unknown"]

        hook_counts = Counter(hooks).most_common(5)
        fmt_counts = Counter(formats).most_common(5)
        theme_counts = Counter(themes).most_common(5)

        # compute average view count
        total_views = 0
        count = 0
        for v in video_analyses:
            try:
                total_views += int(v.video_info.views or 0)
                count += 1
            except (ValueError, TypeError):
                pass
        avg_views = f"{total_views // count:,}" if count else "N/A"

        solo_friendly = [v for v in video_analyses if v.solo_friendly]
        high_profit = [v for v in video_analyses if v.profit_potential == "HIGH"]
        top_video = max(
            video_analyses,
            key=lambda v: int(v.video_info.views or 0),
        ) if video_analyses else None

        # ── insights ──────────────────────────────────────────
        insights = []
        if hook_counts:
            insights.append(
                f"{hook_counts[0][0]} appears in "
                f"{hook_counts[0][1]}/{len(video_analyses)} videos"
            )
        if fmt_counts:
            insights.append(
                f"'{fmt_counts[0][0]}' dominates "
                f"with {fmt_counts[0][1]} videos"
            )
        if theme_counts:
            insights.append(
                f"'{theme_counts[0][0]}' seen in "
                f"{theme_counts[0][1]} videos"
            )
        if solo_friendly:
            insights.append(
                f"{len(solo_friendly)}/{len(video_analyses)} "
                "videos are solo-friendly"
            )
        if high_profit:
            insights.append(
                f"{len(high_profit)} videos rated HIGH profit"
            )

        # ── hot ideas ─────────────────────────────────────────
        hot_ideas = []
        ranked = sorted(
            video_analyses,
            key=lambda v: (
                v.solo_friendly,
                v.profit_potential == "HIGH",
                int(v.video_info.views or 0),
            ),
            reverse=True,
        )
        for v in ranked[:8]:
            icon = "V" if v.solo_friendly else "X"
            hot_ideas.append(
                f"{v.video_info.title[:60]} | "
                f"Hook: {v.hook_type} | Solo: {icon} | "
                f"Views: {v.video_info.views}"
            )

        return TrendReport(
            total_videos_analyzed=len(video_analyses),
            trending_hooks=[f"{h[0]} ({h[1]}x)" for h in hook_counts],
            trending_formats=[f"{f[0]} ({f[1]}x)" for f in fmt_counts],
            trending_themes=[f"{t[0]} ({t[1]}x)" for t in theme_counts],
            hot_ideas=hot_ideas,
            avg_views=avg_views,
            top_video=(
                f"{top_video.video_info.title} "
                f"({top_video.video_info.views} views)"
            ) if top_video else "N/A",
            actionable_insights=insights,
            video_analyses=video_analyses,
        )

    # ------------------------------------------------------------------
    # batch pipeline
    # ------------------------------------------------------------------

    def run_full_analysis(self, video_items: list,
                           callback_progress=None) -> threading.Thread:
        """Launch a background thread that classifies every video
        and calls *callback_progress* with the finished TrendReport."""

        def _worker():
            total = len(video_items)
            results = []
            self.update_progress(f"Analyzing {total} videos...")

            for idx, item in enumerate(video_items):
                title = item["snippet"]["title"]
                self.update_progress(f"[{idx + 1}/{total}] {title[:50]}...")
                analysis = self.analyze_single_video(item, index=idx,
                                                     total=total)
                results.append(analysis)
                time.sleep(0.5)  # rate-limit between API calls

            self.update_progress("Generating trend report...")
            report = self.generate_trend_report(results)
            self.update_progress("Analysis complete!")

            if callback_progress:
                callback_progress(report)

            return report

        thread = threading.Thread(target=_worker)
        thread.start()
        return thread


# ------------------------------------------------------------------
# display helpers
# ------------------------------------------------------------------

def format_views(value) -> str:
    """Convert raw view count to human-readable form (1.2M, 450K)."""
    try:
        n = int(value)
        if n >= 1_000_000:
            return f"{n / 1_000_000:.1f}M"
        if n >= 1_000:
            return f"{n / 1_000:.1f}K"
        return str(n)
    except (ValueError, TypeError):
        return str(value or "N/A")


def format_likes(value) -> str:
    """Convert raw like count to human-readable form (1.2M, 450K)."""
    try:
        n = int(value)
        if n >= 1_000_000:
            return f"{n / 1_000_000:.1f}M"
        if n >= 1_000:
            return f"{n / 1_000:.1f}K"
        return str(n)
    except (ValueError, TypeError):
        return str(value or "N/A")
