"""CLI entry point for quick single-video analysis.

For the full interactive experience, run ``python gui.py`` instead.
"""

import argparse

from src.config import load_config, ensure_dir
from src.youtube_client import YouTubeClient
from src.deepseek_analyzer import DeepseekAnalyzer


def main():
    parser = argparse.ArgumentParser(
        description="Minecraft Video Trend Analyzer (CLI)")
    parser.add_argument("--video-id", "-v", type=str, default=None,
                        help="YouTube video ID to analyse")
    parser.add_argument("--index", "-i", type=int, default=0,
                        help="Index of video from search results (0-based)")
    parser.add_argument("--list", "-l", action="store_true",
                        help="List videos without analysing")
    args = parser.parse_args()

    config = load_config()
    yt = YouTubeClient()

    print("Searching for trending Minecraft videos (last 7 days)...")
    results = yt.search_videos(
        query=config["youtube"]["search"]["query"],
        max_results=config["youtube"]["search"]["max_results"],
        order="viewCount",
    )
    if not results.get("items"):
        print("No videos found. Check your YouTube API key.")
        return

    print(f"\nFound {len(results['items'])} videos:\n")
    for i, item in enumerate(results["items"], 1):
        snippet = item["snippet"]
        print(f"{i}. {snippet['title']}")
        print(f"   Channel: {snippet['channelTitle']}")
        print(f"   Video ID: {item['id']['videoId']}")
        print()

    if args.list:
        return

    # select the video to analyse
    if args.video_id:
        video_id = args.video_id
    else:
        video_id = results["items"][args.index]["id"]["videoId"]

    print(f"Analysing video: {video_id}")
    _analyse_video(video_id)


def _analyse_video(video_id: str):
    """Fetch metadata + comments, send to Deepseek, print results."""
    yt = YouTubeClient()
    video_data = yt.get_video_details(video_id)
    snippet = video_data["items"][0]["snippet"]
    stats = video_data["items"][0].get("statistics", {})

    video_info = {
        "title": snippet.get("title", ""),
        "channel": snippet.get("channelTitle", ""),
        "description": snippet.get("description", ""),
        "views": stats.get("viewCount", "N/A"),
        "likes": stats.get("likeCount", "N/A"),
    }
    print(f"  Title: {video_info['title']}")
    print(f"  Channel: {video_info['channel']}")

    comments_data = yt.get_comments(video_id, max_results=30)

    print("Sending to Deepseek for analysis...")
    analyzer = DeepseekAnalyzer()
    try:
        result = analyzer.analyze_video_structured(video_info, comments_data)
        print("\n" + "=" * 60)
        print("ANALYSIS RESULT")
        print("=" * 60)
        print(result)
        print("=" * 60)

        report_path = ensure_dir("./output") / f"{video_id}_analysis.txt"
        with open(report_path, "w", encoding="utf-8") as handle:
            handle.write(result)
        print(f"\nReport saved to: {report_path}")
    except Exception as exc:
        print(f"Analysis failed: {exc}")


if __name__ == "__main__":
    main()
