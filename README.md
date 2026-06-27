# Minecraft Video Trend Analyzer

A Python desktop application that searches YouTube for trending Minecraft videos, uses AI
to classify why each video went viral, aggregates the results into actionable
trend reports, and generates production-ready clone scripts with step-by-step
shooting guides.

*Built with Python 3.10+, customtkinter, YouTube Data API v3, and Deepseek.*

---

## Table of Contents

- [Features](#features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Interface Walkthrough](#interface-walkthrough)
- [Project Structure](#project-structure)
- [How It Works](#how-it-works)
- [Configuration](#configuration)
- [YouTube Upload](#youtube-upload)
- [Tech Stack](#tech-stack)
- [Design Decisions](#design-decisions)
- [License](#license)

---

## Features

### Core Pipeline
- **Search** YouTube for the most-viewed Minecraft videos from the last 7 days,
  automatically filtering out official brand channels (Mojang, Xbox, etc.)
- **Classify** each video with AI (hook type, format, theme, humour style,
  solo-friendliness, profit potential)
- **Aggregate** 20+ analyses into a trend report showing dominant patterns

### Idea Generation
- **Clone Scripts** — for each of the top 5 profitable videos, the AI generates a
  legally-distinct clone with the same viral mechanism but a different
  mob/character/setting
- **Production Guide** — every script includes exact Minecraft commands, mod
  requirements, shader pack recommendations, camera setup, and a numbered
  shooting workflow
- **SEO Metadata** — auto-generated YouTube title, description, and tags
  optimised for currently-trending keywords

### YouTube Uploader
- OAuth 2.0 browser-based authentication with token persistence
- Resumable upload with progress tracking
- Pre-filled SEO metadata from the idea generator

### Desktop Interface
- Five-tab layout (Trend Report / All Videos / Hot Ideas / Idea Generation /
  Upload)
- Dark/light theme toggle
- Threaded backend — UI stays responsive during long-running operations
- Export reports and scripts to Markdown

---

## Architecture

```
┌───────────────────────┐     ┌─────────────────────┐
│     GUI (gui.py)      │────▶│   TrendAnalyzer     │
│   customtkinter       │     │   (trend_analyzer)  │
│   5-tab interface     │     │                     │
└───────────┬───────────┘     └──────┬──────────────┘
            │                        │
            │  ┌─────────────────────┤
            ├──▶ IdeaGenerator      ├──▶ YouTubeClient
            │   (idea_generator)    │    (youtube_client)
            │                       │
            ├──▶ YouTubeUploader   └──▶ DeepseekAnalyzer
            │   (youtube_uploader)       (deepseek_analyzer)
            │
            └──▶ SettingsDialog
                 (+ .env / config.yaml)
```

### Data Flow

```
YouTube API ──▶ 20 videos (last 7 days)
     │
     ▼
Deepseek AI ──▶ classify each video (hook, format, theme, profit...)
     │
     ▼
Aggregation ──▶ TrendReport (frequency counts, insights, hot ideas)
     │
     ▼
IdeaGenerator ──▶ 5 clone scripts with production guides
     │
     ▼
YouTubeUploader ──▶ OAuth2 → pre-filled SEO → public upload
```

---

## Quick Start

### Prerequisites

- Python 3.10 or later
- A [YouTube Data API v3](https://console.cloud.google.com/) key
- A [Deepseek API](https://platform.deepseek.com/) key

### Installation

```bash
git clone https://github.com/YOUR_USERNAME/minecraft-trend-analyzer.git
cd minecraft-trend-analyzer
pip install -r requirements.txt
```

### Configuration

**Option A — .env file**
Create a `.env` file in the project root:

```
YOUTUBE_API_KEY=your_youtube_api_key
DEEPSEEK_API_KEY=your_deepseek_api_key
```

**Option B — in-app Settings**
Click the gear icon in the top-right corner of the application.

### Running

```bash
# GUI (recommended)
python gui.py

# CLI — list trending videos
python main.py -l

# CLI — analyse a specific video
python main.py -v VIDEO_ID
```

---

## Interface Walkthrough

### 1. Trend Report
After clicking **Find Trends**, the application:
- Searches for 20 trending Minecraft videos
- Analyses each one via Deepseek
- Displays the most common hooks, formats, and themes

### 2. All Videos
Every analysed video shown in detail — title, channel, views, hook type,
format, theme, and a "Why It Went Viral" summary.  Click any video for a
popup with full details and top comments.

### 3. Hot Ideas
Videos ranked by profitability and solo-friendliness.  Each card shows
the raw view count, the dominant hook, and the AI's explanation for why
it performed well.

### 4. Idea Generation
Click **Generate 5 Scripts** to create production-ready clones of the top
videos.  Switch between scripts using the numbered tabs.  Each script
includes:
- Scene-by-scene timing (e.g., `[0-3s] - First-person POV - Walk into dark cave`)
- Required mods and shader packs
- Exact `/give` and `/summon` commands
- A five-step shooting guide

Use **SEO + Upload Tab** to send metadata to the uploader.

### 5. Video Uploader
- **Authenticate** — opens your browser for Google OAuth consent
- **Fill metadata** — auto-populated from the idea generator, or edit manually
- **Select file** — pick a local `.mp4` or `.mov`
- **Upload** — resumable upload with progress tracking, defaulting to public

---

## Project Structure

```
minecraft-trend-analyzer/
├── gui.py                  # Main application window (customtkinter)
├── main.py                 # CLI entry point
├── config.yaml             # App configuration + defaults
├── .env.example            # Environment variable template
├── requirements.txt        # Python dependencies
├── LICENSE                 # MIT License
├── .gitignore
├── src/
│   ├── config.py           # YAML config loader + env interpolation
│   ├── youtube_client.py   # YouTube Data API v3 wrapper
│   ├── deepseek_analyzer.py  # Deepseek chat-completions client
│   ├── trend_analyzer.py   # Search → classify → aggregate pipeline
│   ├── idea_generator.py   # Clone-script generation via Deepseek
│   └── youtube_uploader.py # OAuth2 auth + resumable video upload
└── output/                 # Generated reports and scripts (gitignored)
```

---

## How It Works

### AI Classification
Each video is sent to Deepseek with its title, channel, view count, and top
15 comments.  The AI returns a structured response that gets parsed into
fields:

| Field | Purpose | Example |
|-------|---------|---------|
| HOOK_TYPE | What grabs attention | Jump scare, Extreme numbers |
| FORMAT_STYLE | Content format | Short, Animation, Compilation |
| THEME | Broad category | RTX realism, Manhunt, Mob behavior |
| HUMOR_STYLE | Comedy approach | Absurdist, Surprise, Relatable |
| WHY_VIRAL | Explanation | "Seamless loop tricks viewers..." |
| SOLO_FRIENDLY | Replicable alone? | YES / NO |
| PROFIT_POTENTIAL | Monetisation quality | HIGH / MEDIUM / LOW |

### Response Parsing
The parser handles every reasonable format the AI might return:
- `HOOK_TYPE: Jump scare`
- `- HOOK_TYPE: Jump scare` (bullet prefix)
- `**HOOK_TYPE**: Jump scare` (markdown bold)
- Case-insensitive field matching (`hook_type` / `Hook_Type` / `HOOK TYPE`)

### Fallback Classification
If the AI call fails or returns unparseable output, the system falls back
to keyword-based heuristics on the video title.  This ensures every video
contributes to the trend report even when rate-limited.

### Trend Aggregation
After classifying 20 videos, the system counts how often each hook/format/theme
appears.  Patterns that show up repeatedly are elevated as trends.

---

## Configuration

### config.yaml

```yaml
youtube:
  api_key: ${YOUTUBE_API_KEY}
  search:
    query: "minecraft"
    max_results: 20
    order: "viewCount"
  max_comments: 30

deepseek:
  api_key: ${DEEPSEEK_API_KEY}
  base_url: "https://api.deepseek.com"
  model: "deepseek-v4-flash"
  max_tokens: 4000
  temperature: 0.7

upload:
  privacy: "public"
  category: "20"
```

The `${VAR}` syntax interpolates environment variables at load time.

---

## YouTube Upload

### OAuth Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Navigate to **APIs & Services** → **Credentials**
3. Click **Create Credentials** → **OAuth Client ID**
4. Choose **Desktop App**, give it a name, and download the JSON
5. Rename the file to `client_secrets.json` and place it in the project root

### First Upload

On first upload, the app opens your browser for Google consent.  The
returned refresh token is saved to `.youtube_token.json` — subsequent
uploads skip the browser step.

### Video Classification as Short

YouTube automatically classifies a video as a Short when:
- Duration ≤ 60 seconds
- Aspect ratio is square or vertical (height ≥ width)

If you record in 9:16 portrait and stay under 60s, YouTube treats it as a
Short automatically.

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| GUI Framework | [customtkinter](https://github.com/TomSchimansky/CustomTkinter) 5.2+ |
| YouTube API | [YouTube Data API v3](https://developers.google.com/youtube/v3) |
| YouTube Upload | [google-api-python-client](https://github.com/googleapis/google-api-python-client) |
| AI Backend | [Deepseek](https://platform.deepseek.com/) (v4-flash) |
| Config | PyYAML + python-dotenv |
| Threading | Python stdlib `threading` |

---

## Design Decisions

**Threading over async:**  Python's stdlib `threading` keeps the GUI
responsive without requiring an async event loop.  Since throughput is
bottlenecked by API latency (not CPU), threads are a natural fit.

**Fallback heuristics:**  Every single AI call can fail for reasons beyond
our control (rate limits, network issues, malformed responses).  The
keyword-based classifier guarantees the trend report still produces
meaningful output even in degraded mode.

**Recency filter:**  Searching by `viewCount` alone would surface years-old
viral hits that are no longer relevant to current trends.  The 7-day
`publishedAfter` constraint ensures we only see fresh content.

**Normalised labels:**  The AI may return "Short", "Short (YouTube Shorts)",
or "Short loop" for the same format.  The normalisation layer collapses
these variants into canonical labels so aggregation works correctly.

**Official channel filtering:**  Corporate channels (Mojang, Xbox, Microsoft)
dominate search results but don't represent replicable community content.
They're filtered out automatically.

---

## License

MIT — see [LICENSE](LICENSE) for details.
