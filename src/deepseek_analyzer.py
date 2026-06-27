"""Thin client for the Deepseek API.

Sends chat-completion requests and returns plain-text responses.
The ``_post`` method is the single request primitive; higher-level
methods call it with pre-formatted prompts.
"""

import requests

from src.config import load_config


class DeepseekAnalyzer:
    """Wraps the Deepseek chat-completions endpoint for text-only prompts."""

    def __init__(self):
        self.config = load_config()
        self.api_key = self.config["deepseek"]["api_key"]
        self.base_url = self.config["deepseek"]["base_url"]
        self.model = self.config["deepseek"]["model"]

    # ------------------------------------------------------------------
    # low-level request
    # ------------------------------------------------------------------

    def _post(self, prompt: str, max_tokens: int = 2000,
              temperature: float = 0.7) -> str:
        """Send a single prompt and return the assistant's text reply."""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    # ------------------------------------------------------------------
    # structured video analysis
    # ------------------------------------------------------------------

    def analyze_video_structured(self, video_info: dict,
                                  comments: list[dict]) -> str:
        """Send video metadata + top comments and request a structured
        trend-classification response (hook, format, theme, etc.)."""
        top_comments = sorted(
            comments, key=lambda c: c.get("like_count", 0), reverse=True
        )[:10]
        comments_text = "\n".join(
            f"- {c.get('author', '?')} "
            f"({c.get('like_count', 0)}): {c.get('text', '')[:150]}"
            for c in top_comments
        )

        prompt = IDEO_PROMPT_TEMPLATE.format(
            title=video_info.get("title", "Unknown"),
            channel=video_info.get("channel", "Unknown"),
            views=video_info.get("views", "Unknown"),
            likes=video_info.get("likes", "Unknown"),
            comments=comments_text or "No comments available",
        )
        return self._post(prompt, max_tokens=2000, temperature=0.7)


# ------------------------------------------------------------------
# prompt templates
# ------------------------------------------------------------------

IDEO_PROMPT_TEMPLATE = """You are a YouTube trend analyst for Minecraft \
content. Analyze this video to extract actionable insights.

VIDEO INFO:
- Title: {title}
- Channel: {channel}
- Views: {views}
- Likes: {likes}

TOP COMMENTS:
{comments}

TASK: Extract the following and respond in EXACTLY this format \
(use bullet points, no other text):

HOOK_TYPE: [1-2 word description of the attention-grabbing element - \
e.g., "Jump scare", "Extreme numbers", "Absurdity", "Story"]

FORMAT_STYLE: [Short/Long/Compilation/Series/ASMR style - be specific]

THEME: [Main topic/category - e.g., "RTX realism", "Manhunt", \
"Building challenge", "Mob behavior"]

HUMOR_STYLE: [Comedy approach - e.g., "Absurdist", "Surprise", \
"Relatable", "Dark humor"]

WHY_VIRAL: [2 sentences max - why is this getting views]

SOLO_FRIENDLY: [YES/NO - can a solo creator replicate this?]

PROFIT_POTENTIAL: [HIGH/MEDIUM/LOW - based on views, engagement, \
advertiser safety]

VIDEO_ANALYSIS: [3-4 sentences - describe what happens in this video \
and why it works]
"""
