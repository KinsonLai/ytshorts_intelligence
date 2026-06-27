"""Desktop GUI for the Minecraft Video Trend Analyzer.

Launched via ``python gui.py``.  Provides five tabs:

    * Trend Report   — aggregate results (hooks, formats, themes)
    * All Videos     — per-video classification details
    * Hot Ideas      — solo-friendly + high-profit candidates
    * Idea Generation — AI-generated clone scripts with production guide
    * Video Uploader — OAuth2 YouTube upload with auto-SEO metadata

All long-running work (search, AI analysis, upload) runs on background
threads so the interface stays responsive.  Progress is fed back through
the status bar and button states.

Dependencies: customtkinter, PIL (Pillow), plus the project's own
``src/`` modules.
"""

from __future__ import annotations

import datetime
import threading
from pathlib import Path

import customtkinter as ctk

from src.config import load_config, ensure_dir
from src.trend_analyzer import (
    TrendAnalyzer, format_views, format_likes, TrendReport, VideoAnalysis,
)
from src.idea_generator import IdeaGenerator, VideoScript
from src.youtube_uploader import (
    YouTubeUploader, HAS_GOOGLE_API, CLIENT_SECRETS_PATH,
)

# ------------------------------------------------------------------
# global theme
# ------------------------------------------------------------------
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ==================================================================
# main application window
# ==================================================================

class App(ctk.CTk):
    """Root window — owns all five tabs and coordinates the pipeline."""

    def __init__(self):
        super().__init__()

        self.title("Minecraft Video Trend Analyzer")
        self.geometry("1200x850")
        self.minsize(1000, 700)

        # ── pipeline components ─────────────────────────────
        self.trend_analyzer = TrendAnalyzer(
            progress_callback=self.update_status,
        )
        self.idea_generator = IdeaGenerator()
        self.youtube_uploader: YouTubeUploader | None = None

        # ── state ───────────────────────────────────────────
        self.search_results: list = []
        self.current_report: TrendReport | None = None
        self.current_scripts: list[VideoScript] = []
        self.current_script_index = 0
        self.seo_metadata: dict = {}

        # ── build UI ────────────────────────────────────────
        self._build_header()
        self._build_main_content()
        self._build_status_bar()
        self.update_status("Ready")

    # ------------------------------------------------------------------
    # header bar
    # ------------------------------------------------------------------

    def _build_header(self):
        """Top bar with title, theme toggle, and settings button."""
        header = ctk.CTkFrame(
            self, height=70, corner_radius=0,
            fg_color=["#1a1a1a", "#2b2b2b"],
        )
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        inner = ctk.CTkFrame(header, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=20, pady=10)

        ctk.CTkLabel(
            inner, text="Minecraft Video Trend Analyzer",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(side="left", pady=10)

        btn_row = ctk.CTkFrame(inner, fg_color="transparent")
        btn_row.pack(side="right")

        self.theme_btn = ctk.CTkButton(
            btn_row, text="🌙", width=40, height=40, corner_radius=8,
            command=self._toggle_theme, font=ctk.CTkFont(size=18),
        )
        self.theme_btn.pack(side="left", padx=4)

        ctk.CTkButton(
            btn_row, text="⚙️", width=40, height=40, corner_radius=8,
            command=self._open_settings, font=ctk.CTkFont(size=18),
        ).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # main content — left sidebar + right tab view
    # ------------------------------------------------------------------

    def _build_main_content(self):
        content = ctk.CTkFrame(self, corner_radius=0)
        content.pack(fill="both", expand=True, side="top")

        # ---- left sidebar -------------------------------------------
        left = ctk.CTkFrame(content, corner_radius=0, width=380)
        left.pack(side="left", fill="both")
        left.pack_propagate(False)

        # search controls
        panel = ctk.CTkFrame(left, corner_radius=0)
        panel.pack(fill="x")
        ctk.CTkLabel(
            panel, text="Trending This Week (7 days)",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))

        self.search_var = ctk.StringVar(value="minecraft")
        ctk.CTkEntry(
            panel, textvariable=self.search_var,
            placeholder_text="Search query...",
            font=ctk.CTkFont(size=14), height=40,
        ).pack(fill="x", padx=12, pady=(0, 6))

        self.analyze_btn = ctk.CTkButton(
            panel, text="Find Trends (20 Videos)", height=42,
            corner_radius=8, command=self._on_find_trends,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.analyze_btn.pack(fill="x", padx=12, pady=(0, 12))

        # video list
        ctk.CTkLabel(
            left, text="Videos Analysed",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))

        scroll = ctk.CTkScrollableFrame(left, corner_radius=0)
        scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.videos_container = scroll
        ctk.CTkLabel(
            scroll, text="Click 'Find Trends' to start",
            font=ctk.CTkFont(size=13), text_color="gray",
        ).pack(pady=40)

        # ---- right tab view -----------------------------------------
        right = ctk.CTkFrame(content, corner_radius=0)
        right.pack(side="left", fill="both", expand=True)
        right.pack_propagate(False)

        self.tabs = ctk.CTkTabview(right, anchor="w")
        self.tabs.add("Trend Report")
        self.tabs.add("All Videos")
        self.tabs.add("Hot Ideas")
        self.tabs.add("Idea Generation")
        self.tabs.add("Video Uploader")
        self.tabs.pack(fill="both", expand=True, padx=8, pady=8)

        self._build_trend_tab(self.tabs.tab("Trend Report"))
        self._build_all_videos_tab(self.tabs.tab("All Videos"))
        self._build_ideas_tab(self.tabs.tab("Hot Ideas"))
        self._build_idea_gen_tab(self.tabs.tab("Idea Generation"))
        self._build_uploader_tab(self.tabs.tab("Video Uploader"))

    # ------------------------------------------------------------------
    # tab builders
    # ------------------------------------------------------------------

    def _build_trend_tab(self, tab):
        """Aggregated statistics: hooks, formats, themes, insights."""
        main = ctk.CTkScrollableFrame(tab, corner_radius=0)
        main.pack(fill="both", expand=True)

        # summary card
        self.report_summary = ctk.CTkFrame(main, corner_radius=8)
        self.report_summary.pack(fill="x", padx=8, pady=(8, 0))
        ctk.CTkLabel(
            self.report_summary, text="TREND REPORT",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 4))
        self.report_stats = ctk.CTkLabel(
            self.report_summary, text="No data yet",
            font=ctk.CTkFont(size=12), text_color="gray",
        )
        self.report_stats.pack(anchor="w", padx=16, pady=(0, 8))

        # dynamically-built field cards
        for title, attr in [
            ("Top Hooks", "hooks_label"),
            ("Trending Formats", "formats_label"),
            ("Trending Themes", "themes_label"),
            ("Actionable Insights", "insights_label"),
        ]:
            frame = ctk.CTkFrame(main, corner_radius=8)
            frame.pack(fill="x", padx=8, pady=(8, 0))
            ctk.CTkLabel(
                frame, text=title,
                font=ctk.CTkFont(size=13, weight="bold"),
            ).pack(anchor="w", padx=12, pady=(10, 4))
            lbl = ctk.CTkLabel(
                frame, text="",
                font=ctk.CTkFont(size=12), justify="left",
            )
            lbl.pack(anchor="w", padx=12, pady=(0, 10))
            setattr(self, attr, lbl)

        # export row
        btn_row = ctk.CTkFrame(main, fg_color="transparent")
        btn_row.pack(fill="x", padx=8, pady=(8, 8))
        ctk.CTkButton(
            btn_row, text="Copy Report", width=120, height=34,
            corner_radius=6, command=self._copy_report,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btn_row, text="Save .md", width=120, height=34,
            corner_radius=6, command=self._save_report,
        ).pack(side="left")

    def _build_all_videos_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, corner_radius=0)
        scroll.pack(fill="both", expand=True)
        self.all_videos_container = scroll
        ctk.CTkLabel(
            scroll, text="Run analysis to see all videos",
            font=ctk.CTkFont(size=13), text_color="gray",
        ).pack(pady=40)

    def _build_ideas_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, corner_radius=0)
        scroll.pack(fill="both", expand=True)
        self.ideas_container = scroll
        ctk.CTkLabel(
            scroll, text="Run analysis to get hot video ideas",
            font=ctk.CTkFont(size=13), text_color="gray",
        ).pack(pady=40)

    def _build_idea_gen_tab(self, tab):
        main = ctk.CTkScrollableFrame(tab, corner_radius=0)
        main.pack(fill="both", expand=True)

        header = ctk.CTkFrame(main, corner_radius=8)
        header.pack(fill="x", padx=8, pady=(8, 0))
        ctk.CTkLabel(
            header, text="Generate 5 Video Scripts",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 4))
        ctk.CTkLabel(
            header,
            text="AI creates a modified script for each "
                 "of the top 5 profitable videos",
            font=ctk.CTkFont(size=12), text_color="gray",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        self.gen_idea_btn = ctk.CTkButton(
            main, text="Generate 5 Scripts from Top Videos",
            height=42, corner_radius=8, command=self._on_generate_ideas,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.gen_idea_btn.pack(fill="x", padx=12, pady=(8, 8))

        self.script_selector = ctk.CTkFrame(main, fg_color="transparent")
        self.script_selector.pack(fill="x", padx=8, pady=(0, 4))

        self.script_info = ctk.CTkLabel(
            main, text="", font=ctk.CTkFont(size=11), text_color="gray",
        )
        self.script_info.pack(anchor="w", padx=16, pady=(0, 4))

        self.script_display = ctk.CTkTextbox(
            main, wrap="word", font=ctk.CTkFont(size=12),
            corner_radius=8, height=200,
        )
        self.script_display.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.script_display.insert(
            "0.0",
            "Run trend analysis first, then click 'Generate Scripts' "
            "to create 5 video scripts with full production guides.",
        )

        actions = ctk.CTkFrame(main, fg_color="transparent")
        actions.pack(fill="x", padx=8, pady=(0, 8))
        ctk.CTkButton(
            actions, text="Copy", width=80, height=34,
            corner_radius=6,
            command=lambda: self._copy_to_clipboard(
                self.script_display.get("0.0", "end")
            ),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            actions, text="Save", width=80, height=34,
            corner_radius=6, command=self._save_script,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            actions, text="SEO + Upload Tab", width=140, height=34,
            corner_radius=6, command=self._on_generate_seo,
            font=ctk.CTkFont(weight="bold"),
        ).pack(side="left")

    def _build_uploader_tab(self, tab):
        """YouTube upload tab: auth, metadata form, file picker."""
        main = ctk.CTkScrollableFrame(tab, corner_radius=0)
        main.pack(fill="both", expand=True)

        header = ctk.CTkFrame(main, corner_radius=8)
        header.pack(fill="x", padx=8, pady=(8, 0))
        ctk.CTkLabel(
            header, text="Upload to YouTube",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 4))

        status_text = (
            "API ready"
            if HAS_GOOGLE_API
            else "Install: pip install google-api-python-client "
                 "google-auth-oauthlib"
        )
        ctk.CTkLabel(
            header, text=status_text,
            font=ctk.CTkFont(size=12), text_color="gray",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        self.upload_auth_btn = ctk.CTkButton(
            main, text="Authenticate with YouTube", height=36,
            corner_radius=8, command=self._on_auth_uploader,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.upload_auth_btn.pack(fill="x", padx=12, pady=(8, 4))

        self.upload_auth_status = ctk.CTkLabel(
            main, text="Not authenticated",
            font=ctk.CTkFont(size=11), text_color="gray",
        )
        self.upload_auth_status.pack(anchor="w", padx=16, pady=(0, 8))

        # ---- metadata form ----
        meta = ctk.CTkFrame(main, corner_radius=8)
        meta.pack(fill="x", padx=8, pady=(4, 8))

        ctk.CTkLabel(
            meta, text="Title:",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 2))
        self.upload_title = ctk.CTkEntry(
            meta, font=ctk.CTkFont(size=12), height=36,
        )
        self.upload_title.pack(fill="x", padx=12, pady=(0, 6))

        ctk.CTkLabel(
            meta, text="Description:",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", padx=12, pady=(6, 2))
        self.upload_desc = ctk.CTkTextbox(
            meta, wrap="word", font=ctk.CTkFont(size=11), height=80,
        )
        self.upload_desc.pack(fill="x", padx=12, pady=(0, 6))
        self.upload_desc.insert("0.0", "")

        ctk.CTkLabel(
            meta, text="Tags (comma-separated):",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", padx=12, pady=(6, 2))
        self.upload_tags = ctk.CTkEntry(
            meta, font=ctk.CTkFont(size=12), height=36,
        )
        self.upload_tags.pack(fill="x", padx=12, pady=(0, 10))

        # ---- file picker ----
        self.upload_file_btn = ctk.CTkButton(
            main, text="Select Video File", height=36,
            corner_radius=8, command=self._on_select_video_file,
        )
        self.upload_file_btn.pack(fill="x", padx=12, pady=(8, 4))
        self.upload_file_label = ctk.CTkLabel(
            main, text="No file selected",
            font=ctk.CTkFont(size=11), text_color="gray",
        )
        self.upload_file_label.pack(anchor="w", padx=16, pady=(0, 8))

        # ---- upload button ----
        self.upload_go_btn = ctk.CTkButton(
            main, text="Upload to YouTube", height=42,
            corner_radius=8, command=self._on_upload,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.upload_go_btn.pack(fill="x", padx=12, pady=(4, 8))

        self.upload_result = ctk.CTkTextbox(
            main, wrap="word", font=ctk.CTkFont(size=11),
            corner_radius=8, height=60, state="disabled",
        )
        self.upload_result.pack(fill="x", padx=8, pady=(0, 8))

    def _build_status_bar(self):
        status = ctk.CTkFrame(
            self, height=32, corner_radius=0,
            fg_color=["#1a1a1a", "#2b2b2b"],
        )
        status.pack(fill="x", side="bottom")
        status.pack_propagate(False)

        self.status_label = ctk.CTkLabel(
            status, text="Ready", anchor="w",
            font=ctk.CTkFont(size=11),
        )
        self.status_label.pack(side="left", padx=16, pady=6)

        self.progress_label = ctk.CTkLabel(
            status, text="", anchor="e",
            font=ctk.CTkFont(size=11),
        )
        self.progress_label.pack(side="right", padx=16, pady=6)

    # ------------------------------------------------------------------
    # shared helpers
    # ------------------------------------------------------------------

    def _toggle_theme(self):
        mode = "light" if ctk.get_appearance_mode() == "dark" else "dark"
        ctk.set_appearance_mode(mode)
        self.theme_btn.configure(text="☀️" if mode == "dark" else "🌙")

    def _open_settings(self):
        SettingsDialog(self)

    def update_status(self, msg: str):
        """Push a message to the status bar (thread-safe via tkinter)."""
        self.status_label.configure(text=msg)
        self.progress_label.update()

    def _copy_to_clipboard(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update_status("Copied to clipboard")

    # ==================================================================
    # trend analysis tab
    # ==================================================================

    def _on_find_trends(self):
        """Launch full search + classify + aggregate pipeline."""
        self.analyze_btn.configure(state="disabled", text="Analysing...")
        self.update_status("Starting trend analysis...")

        def _worker():
            try:
                query = self.search_var.get().strip() or "minecraft"
                results = self.trend_analyzer.search_popular_videos(
                    query=query, max_results=20,
                )
                self.search_results = results
                self.update_status(
                    f"Found {len(results)} videos - analysing..."
                )
                self.trend_analyzer.run_full_analysis(
                    results, callback_progress=self._on_report_complete,
                )
            except Exception as exc:
                self.update_status(f"Error: {exc}")
                self.after(0, lambda: self.analyze_btn.configure(
                    state="normal", text="Find Trends (20 Videos)",
                ))

        threading.Thread(target=_worker).start()

    def _on_report_complete(self, report: TrendReport):
        """Called from background thread — schedule display on main thread."""
        self.current_report = report
        self.after(0, lambda: self._display_report(report))

    def _display_report(self, report: TrendReport):
        """Populate all UI panels with the TrendReport data."""
        self.analyze_btn.configure(
            state="normal", text="Find Trends (20 Videos)",
        )
        self.update_status("Analysis complete!")

        self.report_stats.configure(
            text=f"Analysed: {report.total_videos_analyzed} videos | "
                 f"Avg Views: {report.avg_views}",
        )
        self.hooks_label.configure(
            text="\n".join(report.trending_hooks) if report.trending_hooks
            else "No data",
        )
        self.formats_label.configure(
            text="\n".join(report.trending_formats)
            if report.trending_formats else "No data",
        )
        self.themes_label.configure(
            text="\n".join(report.trending_themes)
            if report.trending_themes else "No data",
        )
        self.insights_label.configure(
            text="\n".join(report.actionable_insights)
            if report.actionable_insights else "No insights yet",
        )
        self._display_all_videos(report.video_analyses)
        self._display_ideas(report.video_analyses)
        self._display_videos_list(report.video_analyses)

    def _display_videos_list(self, analyses):
        """Left sidebar: clickable list sorted by view count."""
        for widget in self.videos_container.winfo_children():
            widget.destroy()
        for v in sorted(
            analyses,
            key=lambda x: int(x.video_info.views or 0),
            reverse=True,
        ):
            card = ctk.CTkFrame(self.videos_container, corner_radius=8)
            card.pack(fill="x", padx=4, pady=4)

            title_lbl = ctk.CTkLabel(
                card,
                text=v.video_info.title[:45]
                + ("..." if len(v.video_info.title) > 45 else ""),
                font=ctk.CTkFont(size=12, weight="bold"),
                anchor="w", cursor="hand2",
            )
            title_lbl.pack(fill="x", padx=(10, 10), pady=(8, 2))
            title_lbl.bind(
                "<Button-1>",
                lambda _e, analysis=v: self._show_video_detail(analysis),
            )

            # icon badges for quick scanning
            solo_icon = "V" if v.solo_friendly else "X"
            profit_icon = (
                "$" if v.profit_potential == "HIGH"
                else ("~" if v.profit_potential == "MEDIUM" else "-")
            )
            ctk.CTkLabel(
                card,
                text=f"{solo_icon} {profit_icon} "
                     f"{format_views(v.video_info.views)} | {v.hook_type}",
                font=ctk.CTkFont(size=10), text_color="gray",
            ).pack(anchor="w", padx=10, pady=(0, 8))

    def _display_all_videos(self, analyses):
        """All Videos tab: full detail for every analysis."""
        for widget in self.all_videos_container.winfo_children():
            widget.destroy()
        for v in sorted(
            analyses,
            key=lambda x: int(x.video_info.views or 0),
            reverse=True,
        ):
            card = ctk.CTkFrame(self.all_videos_container, corner_radius=8)
            card.pack(fill="x", padx=6, pady=4)

            ctk.CTkLabel(
                card, text=v.video_info.title,
                font=ctk.CTkFont(size=13, weight="bold"),
                anchor="w",
            ).pack(anchor="w", padx=12, pady=(10, 2))

            meta = (
                f"{v.video_info.channel} | "
                f"{format_views(v.video_info.views)} views | "
                f"{format_likes(v.video_info.likes)} likes"
            )
            ctk.CTkLabel(
                card, text=meta,
                font=ctk.CTkFont(size=11), text_color="gray", anchor="w",
            ).pack(anchor="w", padx=12, pady=(0, 2))

            tags = (
                f"Hook: {v.hook_type} | "
                f"Format: {v.format_style} | "
                f"Theme: {v.theme}"
            )
            ctk.CTkLabel(
                card, text=tags,
                font=ctk.CTkFont(size=10),
                text_color=["gray50", "gray60"], anchor="w",
            ).pack(anchor="w", padx=12, pady=(0, 8))

    def _display_ideas(self, analyses):
        """Hot Ideas tab: ranked solo-friendly candidates."""
        for widget in self.ideas_container.winfo_children():
            widget.destroy()

        hot = sorted(
            [v for v in analyses if v.solo_friendly],
            key=lambda x: (
                x.profit_potential == "HIGH",
                int(x.video_info.views or 0),
            ),
            reverse=True,
        )
        if not hot:
            ctk.CTkLabel(
                self.ideas_container,
                text="No solo-friendly videos found",
                font=ctk.CTkFont(size=13), text_color="gray",
            ).pack(pady=40)
            return

        for rank, v in enumerate(hot[:8], 1):
            card = ctk.CTkFrame(
                self.ideas_container, corner_radius=8,
                fg_color=["#1a3a1a", "#1a2a1a"],
            )
            card.pack(fill="x", padx=6, pady=4)

            header = ctk.CTkFrame(card, fg_color="transparent")
            header.pack(fill="x", padx=12, pady=(10, 4))
            ctk.CTkLabel(
                header, text=f"#{rank}",
                font=ctk.CTkFont(size=14, weight="bold"), width=30,
            ).pack(side="left")
            ctk.CTkLabel(
                header,
                text=v.video_info.title[:50]
                + ("..." if len(v.video_info.title) > 50 else ""),
                font=ctk.CTkFont(size=12, weight="bold"), anchor="w",
            ).pack(side="left")

            detail = (
                f"{format_views(v.video_info.views)} views | "
                f"Hook: {v.hook_type} | Format: {v.format_style}"
            )
            ctk.CTkLabel(
                card, text=detail,
                font=ctk.CTkFont(size=11), text_color="gray", anchor="w",
            ).pack(anchor="w", padx=12, pady=(0, 4))

            why = (
                v.why_viral[:120]
                + ("..." if len(v.why_viral) > 120 else "")
            )
            ctk.CTkLabel(
                card, text=why,
                font=ctk.CTkFont(size=11), anchor="w",
                text_color=["#4a9a4a", "#6aba6a"],
            ).pack(anchor="w", padx=12, pady=(0, 10))

    def _show_video_detail(self, analysis: VideoAnalysis):
        """Open a popup with full per-video breakdown."""
        AnalysisDetailWindow(self, analysis)

    # ==================================================================
    # idea generation tab
    # ==================================================================

    def _on_generate_ideas(self):
        """Generate 5 clone scripts from the top solo-friendly videos."""
        if not self.current_report or not self.current_report.video_analyses:
            self.update_status("Run trend analysis first")
            return
        self.gen_idea_btn.configure(
            state="disabled", text="Generating 5 scripts...",
        )
        self.update_status("Generating scripts from top 5 videos...")

        def _worker():
            try:
                scripts = self.idea_generator.generate_multiple_scripts(
                    self.current_report.video_analyses, count=5,
                )
                self.current_scripts = scripts
                self.current_script_index = 0
                self.after(0, self._display_scripts)
            except Exception as exc:
                self.update_status(f"Error: {exc}")
                self.after(0, lambda: self.gen_idea_btn.configure(
                    state="normal",
                    text="Generate 5 Scripts from Top Videos",
                ))

        threading.Thread(target=_worker).start()

    def _display_scripts(self):
        """Show the first generated script and build selector tabs."""
        self.gen_idea_btn.configure(
            state="normal", text="Generate 5 Scripts from Top Videos",
        )
        if not self.current_scripts:
            self.update_status("No scripts generated")
            return
        self.update_status(
            f"Generated {len(self.current_scripts)} scripts",
        )
        self._show_script(0)

    def _show_script(self, index: int):
        """Render script *index* into the text display area."""
        if index < 0 or index >= len(self.current_scripts):
            return
        self.current_script_index = index
        script = self.current_scripts[index]
        self._build_script_selector()

        text = (
            f"VIDEO SCRIPT #{index + 1} OF {len(self.current_scripts)}\n"
            f"{'=' * 60}\n\n"
            f"ORIGINAL: {script.original_title[:80]}\n"
            f"VIDEO ID: {script.original_video_id}\n\n"
            f"TITLE: {script.title}\n\n"
            f"HOOK TYPE: {script.hook_type}\n"
            f"DURATION: {script.duration_seconds}s | YouTube Shorts\n\n"
            f"{'=' * 60}\n"
            f"{script.scene_script}\n\n"
            f"{'=' * 60}\n"
            f"MODS: {', '.join(script.mods_required) if script.mods_required else 'None (vanilla)'}\n"
            f"SHADER: {script.shader_pack}\n"
            f"CAMERA: {script.camera_setup}\n"
        )
        self.script_display.delete("0.0", "end")
        self.script_display.insert("0.0", text)
        self.script_info.configure(
            text=(
                f"Script {index + 1}/{len(self.current_scripts)} | "
                f"Original: {script.original_title[:60]}..."
            ),
        )

    def _build_script_selector(self):
        """Row of tab-like buttons to switch between generated scripts."""
        for widget in self.script_selector.winfo_children():
            widget.destroy()
        for idx, scr in enumerate(self.current_scripts):
            label = f"#{idx + 1}: {scr.original_title[:30]}..."
            btn = ctk.CTkButton(
                self.script_selector, text=label, height=28,
                corner_radius=6, font=ctk.CTkFont(size=11), width=150,
                fg_color=(
                    ["#333", "#ddd"]
                    if idx == self.current_script_index
                    else "transparent"
                ),
                command=lambda i=idx: self._show_script(i),
            )
            btn.pack(side="left", padx=3, pady=4)

    def _save_script(self):
        """Save the currently displayed script to a .md file."""
        if not self.current_scripts:
            self.update_status("No script to save")
            return
        from tkinter import filedialog

        scr = self.current_scripts[self.current_script_index]
        safe_name = "".join(
            c for c in scr.title[:30] if c.isalnum() or c in " _-"
        ).strip()
        default_name = (
            f"script_{self.current_script_index + 1}_{safe_name}.md"
        )
        path = filedialog.asksaveasfilename(
            initialdir=str(ensure_dir("./output")),
            initialfile=default_name,
            defaultextension=".md",
            filetypes=[("Markdown", "*.md"), ("All", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.script_display.get("0.0", "end"))
            self.update_status(f"Saved to {path}")
        except Exception as exc:
            self.update_status(f"Save error: {exc}")

    def _on_generate_seo(self):
        """Generate SEO metadata and pre-fill the Uploader tab."""
        if not self.current_scripts:
            self.update_status("Generate scripts first")
            return
        if not self.current_report:
            self.update_status("Run trend analysis first")
            return

        scr = self.current_scripts[self.current_script_index]
        self.update_status("Generating SEO metadata...")

        def _worker():
            try:
                keywords = ", ".join(
                    self.current_report.trending_hooks[:3]
                    + self.current_report.trending_themes[:3]
                )
                meta = self.idea_generator.generate_seo_metadata(
                    scr.title, scr.scene_script, keywords,
                )
                self.seo_metadata = meta
                self.after(0, lambda: self._fill_uploader_tab(meta))
            except Exception as exc:
                self.update_status(f"SEO error: {exc}")

        threading.Thread(target=_worker).start()

    def _fill_uploader_tab(self, metadata: dict):
        """Populate upload tab fields from SEO output, switch to it."""
        self.upload_title.delete(0, "end")
        self.upload_title.insert(0, metadata.get("title", ""))
        self.upload_desc.delete("0.0", "end")
        self.upload_desc.insert("0.0", metadata.get("description", ""))
        self.upload_tags.delete(0, "end")
        self.upload_tags.insert(0, metadata.get("tags", ""))
        self.tabs.set("Video Uploader")
        self.update_status("SEO metadata ready - select your video file")

    # ==================================================================
    # uploader tab
    # ==================================================================

    def _on_auth_uploader(self):
        """Initiate OAuth2 browser flow for YouTube."""
        if not HAS_GOOGLE_API:
            self.update_status(
                "Install google-api-python-client and google-auth-oauthlib",
            )
            return
        if not CLIENT_SECRETS_PATH.exists():
            self.update_status(
                f"Missing {CLIENT_SECRETS_PATH} — "
                "download from Google Cloud Console",
            )
            return
        self.upload_auth_btn.configure(
            state="disabled", text="Authorising...",
        )

        def _worker():
            try:
                self.youtube_uploader = YouTubeUploader(
                    progress_callback=self.update_status,
                )
                self.youtube_uploader.authenticate()
                self.after(
                    0,
                    lambda: self.upload_auth_status.configure(
                        text="Authenticated", text_color="#4a9a4a",
                    ),
                )
                self.after(
                    0,
                    lambda: self.upload_auth_btn.configure(
                        state="normal", text="Re-authenticate",
                    ),
                )
                self.update_status("YouTube authenticated")
            except Exception as exc:
                self.update_status(f"Auth error: {exc}")
                self.after(
                    0,
                    lambda: self.upload_auth_btn.configure(
                        state="normal",
                        text="Authenticate with YouTube",
                    ),
                )

        threading.Thread(target=_worker).start()

    def _on_select_video_file(self):
        """Open a file dialog for choosing a local video file."""
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            filetypes=[
                ("Video files", "*.mp4 *.mov *.avi *.mkv *.webm"),
                ("All", "*.*"),
            ],
        )
        if path:
            self.video_file_path = path
            self.upload_file_label.configure(
                text=f"{Path(path).name}",
            )
            self.update_status(f"Selected: {Path(path).name}")

    def _on_upload(self):
        """Upload the selected file to YouTube with current metadata."""
        if not hasattr(self, 'video_file_path'):
            self.update_status("Select a video file first")
            return
        if not self.youtube_uploader or \
                not self.youtube_uploader._credentials:
            self.update_status("Authenticate first")
            return

        title = self.upload_title.get().strip()
        desc = self.upload_desc.get("0.0", "end").strip()
        tags = self.upload_tags.get().strip()
        if not title:
            self.update_status("Enter a title")
            return

        self.upload_go_btn.configure(
            state="disabled", text="Uploading...",
        )

        def _worker():
            try:
                result = self.youtube_uploader.upload_video(
                    self.video_file_path, title, desc, tags,
                    privacy="public", category="20",
                )
                self.after(0, lambda: self._show_upload_result(result))
            except Exception as exc:
                self.update_status(f"Upload error: {exc}")
                self.after(
                    0,
                    lambda: self.upload_go_btn.configure(
                        state="normal", text="Upload to YouTube",
                    ),
                )

        threading.Thread(target=_worker).start()

    def _show_upload_result(self, result: dict):
        """Display the final YouTube URL after a successful upload."""
        self.upload_go_btn.configure(
            state="normal", text="Upload to YouTube",
        )
        self.update_status(f"Uploaded: {result['url']}")
        self.upload_result.configure(state="normal")
        self.upload_result.delete("0.0", "end")
        self.upload_result.insert(
            "0.0",
            f"UPLOADED SUCCESSFULLY\n\n"
            f"Video URL: {result['url']}\n"
            f"Video ID: {result['video_id']}",
        )
        self.upload_result.configure(state="disabled")

    # ==================================================================
    # report export
    # ==================================================================

    def _copy_report(self):
        if not self.current_report:
            self.update_status("No report to copy")
            return
        self._copy_to_clipboard(
            self._format_report_text(self.current_report),
        )

    def _save_report(self):
        if not self.current_report:
            self.update_status("No report to save")
            return
        from tkinter import filedialog

        default_name = (
            f"trend_report_"
            f"{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        )
        path = filedialog.asksaveasfilename(
            initialdir=str(ensure_dir("./output")),
            initialfile=default_name,
            defaultextension=".md",
            filetypes=[("Markdown", "*.md"), ("All", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    self._format_report_text(self.current_report),
                )
            self.update_status(f"Saved to {path}")
        except Exception as exc:
            self.update_status(f"Save error: {exc}")

    @staticmethod
    def _format_report_text(report: TrendReport) -> str:
        """Serialize a TrendReport to Markdown."""
        lines = [
            "# Minecraft Video Trend Report",
            f"\n**Analysed:** {report.total_videos_analyzed} videos | "
            f"**Avg Views:** {report.avg_views}",
            f"\n**Top Video:** {report.top_video}",
            "\n---\n",
            "## Top Hooks",
            "\n".join(f"- {h}" for h in report.trending_hooks),
            "\n---\n",
            "## Trending Formats",
            "\n".join(f"- {f}" for f in report.trending_formats),
            "\n---\n",
            "## Trending Themes",
            "\n".join(f"- {t}" for t in report.trending_themes),
            "\n---\n",
            "## Key Insights",
            "\n".join(f"- {i}" for i in report.actionable_insights),
            "\n---\n",
            "## Hot Video Ideas",
            "\n".join(f"- {idea}" for idea in report.hot_ideas),
            "\n---\n",
            "## All Videos Analysed",
        ]
        for v in sorted(
            report.video_analyses,
            key=lambda x: int(x.video_info.views or 0),
            reverse=True,
        ):
            lines.append(f"\n### {v.video_info.title}")
            lines.append(
                f"**Channel:** {v.video_info.channel} | "
                f"**Views:** {format_views(v.video_info.views)}",
            )
            lines.append(
                f"**Hook:** {v.hook_type} | "
                f"**Format:** {v.format_style} | "
                f"**Theme:** {v.theme}",
            )
            lines.append(
                f"**Solo-Friendly:** "
                f"{'YES' if v.solo_friendly else 'NO'} | "
                f"**Profit:** {v.profit_potential}",
            )
            lines.append(f"**Why Viral:** {v.why_viral}")
        return "\n".join(lines)


# ==================================================================
# modal: per-video detail popup
# ==================================================================

class AnalysisDetailWindow(ctk.CTkToplevel):
    """Modal window showing full analysis for a single video."""

    def __init__(self, parent, analysis: VideoAnalysis):
        super().__init__(parent)
        self.title(f"Analysis: {analysis.video_info.title[:40]}")
        self.geometry("700x600")
        self.transient(parent)
        self.focus()

        scroll = ctk.CTkScrollableFrame(self, corner_radius=0)
        scroll.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            scroll, text=analysis.video_info.title,
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(anchor="w", pady=(0, 8))

        ctk.CTkLabel(
            scroll,
            text=(
                f"{analysis.video_info.channel} | "
                f"{format_views(analysis.video_info.views)} views | "
                f"{format_likes(analysis.video_info.likes)} likes"
            ),
            font=ctk.CTkFont(size=13), text_color="gray",
        ).pack(anchor="w", pady=(0, 16))

        for label, value in [
            ("Hook Type", analysis.hook_type),
            ("Format", analysis.format_style),
            ("Theme", analysis.theme),
            ("Humor Style", analysis.humor_style),
            ("Solo-Friendly", "YES" if analysis.solo_friendly else "NO"),
            ("Profit Potential", analysis.profit_potential),
        ]:
            row = ctk.CTkFrame(scroll, corner_radius=6)
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(
                row, text=label, font=ctk.CTkFont(weight="bold"),
                width=120, anchor="w",
            ).pack(side="left", padx=(8, 0), pady=6)
            ctk.CTkLabel(
                row, text=value, font=ctk.CTkFont(size=12), anchor="w",
            ).pack(side="left", padx=(0, 8), pady=6, fill="x", expand=True)

        why_frame = ctk.CTkFrame(
            scroll, corner_radius=8,
            fg_color=["#1a2a3a", "#1a2a3a"],
        )
        why_frame.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(
            why_frame, text="Why It Went Viral",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 4))
        ctk.CTkLabel(
            why_frame, text=analysis.why_viral,
            font=ctk.CTkFont(size=12), anchor="w",
        ).pack(anchor="w", padx=12, pady=(0, 10))

        top_comments = sorted(
            analysis.comments,
            key=lambda c: c.like_count, reverse=True,
        )[:10]
        cmt_frame = ctk.CTkFrame(scroll, corner_radius=8)
        cmt_frame.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(
            cmt_frame,
            text=f"Top {len(top_comments)} Comments",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 6))
        for c in top_comments:
            card = ctk.CTkFrame(cmt_frame, corner_radius=6)
            card.pack(fill="x", padx=8, pady=3)
            ctk.CTkLabel(
                card,
                text=f"{c.author} ({format_likes(c.like_count)} likes)",
                font=ctk.CTkFont(size=11, weight="bold"), anchor="w",
            ).pack(anchor="w", padx=8, pady=(6, 2))
            ctk.CTkLabel(
                card,
                text=c.text[:180] + ("..." if len(c.text) > 180 else ""),
                font=ctk.CTkFont(size=12), anchor="w",
            ).pack(anchor="w", padx=8, pady=(0, 6))

        ctk.CTkButton(
            scroll, text="Close", height=36, corner_radius=8,
            command=self.destroy,
        ).pack(pady=(16, 0))


# ==================================================================
# modal: settings dialog
# ==================================================================

class SettingsDialog(ctk.CTkToplevel):
    """Modal for editing API keys and search query."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Settings")
        self.geometry("550x500")
        self.resizable(False, False)
        self.transient(parent)
        self.focus()

        ctk.CTkLabel(
            self, text="Settings",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(pady=(20, 10))

        body = ctk.CTkFrame(self, corner_radius=0)
        body.pack(fill="both", expand=True, padx=20, pady=10)

        try:
            cfg = load_config()
            yt_key = cfg.get("youtube", {}).get("api_key", "")
            ds_key = cfg.get("deepseek", {}).get("api_key", "")
            query = (
                cfg.get("youtube", {})
                .get("search", {})
                .get("query", "")
            )
        except Exception:
            yt_key = ds_key = ""
            query = "minecraft"

        ctk.CTkLabel(
            body, text="YouTube API Key:",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", pady=(10, 2))
        self.yt_entry = ctk.CTkEntry(body, show="*", width=450)
        self.yt_entry.insert(0, yt_key)
        self.yt_entry.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            body, text="Deepseek API Key:",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", pady=(10, 2))
        self.ds_entry = ctk.CTkEntry(body, show="*", width=450)
        self.ds_entry.insert(0, ds_key)
        self.ds_entry.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            body, text="Search Query:",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", pady=(10, 2))
        self.query_entry = ctk.CTkEntry(body, width=450)
        self.query_entry.insert(0, query)
        self.query_entry.pack(fill="x", pady=(0, 10))

        note = (
            "For upload: place client_secrets.json in project root\n"
            "(Google Cloud Console > OAuth 2.0 > Desktop App)"
        )
        ctk.CTkLabel(
            body, text=note,
            font=ctk.CTkFont(size=10), text_color="gray",
        ).pack(pady=(8, 8))

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=15)
        ctk.CTkButton(
            btn_row, text="Save & Close", width=140, height=36,
            corner_radius=8, command=self._save_and_close,
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            btn_row, text="Cancel", width=140, height=36,
            corner_radius=8, command=self.destroy,
        ).pack(side="left", padx=6)

    def _save_and_close(self):
        """Persist keys to .env and update config.yaml query."""
        import yaml
        from pathlib import Path as P

        yt_key = self.yt_entry.get().strip()
        ds_key = self.ds_entry.get().strip()
        query = self.query_entry.get().strip()

        env_path = P(__file__).parent / ".env"
        with open(env_path, "w", encoding="utf-8") as handle:
            handle.write(
                f"YOUTUBE_API_KEY={yt_key}\n"
                f"DEEPSEEK_API_KEY={ds_key}\n",
            )

        config_path = P(__file__).parent / "config.yaml"
        with open(config_path, "r", encoding="utf-8") as handle:
            cfg = yaml.safe_load(handle)
        if query:
            cfg["youtube"]["search"]["query"] = query
        with open(config_path, "w", encoding="utf-8") as handle:
            yaml.dump(cfg, handle)

        self.destroy()


# ==================================================================
# entry point
# ==================================================================

def main():
    App().mainloop()


if __name__ == "__main__":
    main()
