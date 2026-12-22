#!/usr/bin/env python3
"""Builds deployable static web/index.html for Open Voice & Video AI Radar."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_JSON = ROOT / "data" / "radar_data.json"
WEB_DIR = ROOT / "web"
ARTIFACT_TEMPLATE = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/aaa151ae-0091-4f48-8eec-1b6fdc07ee2f/open_voice_video_ai_radar_mvp.html"
)

STANDALONE_THEME_CSS = """
    :root {
      --background: #f8fafc;
      --card: #ffffff;
      --border: #e2e8f0;
      --card-border: #f1f5f9;
      --foreground: #0f172a;
      --muted-foreground: #64748b;
      --placeholder: #94a3b8;
      --primary: #0f766e;
      --primary-foreground: #ffffff;
      --accent: #f1f5f9;
      --link: #0f766e;
      --success: #15803d;
      --warning: #b45309;
      --error: #b91c1c;
      --chart-1: #0f766e;
      --chart-2: #0284c7;
      --chart-3: #d97706;
      --chart-4: #4f46e5;
      --chart-5: #dc2626;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --background: #0b1120;
        --card: #111827;
        --border: #1f2937;
        --card-border: #1f2937;
        --foreground: #f1f5f9;
        --muted-foreground: #94a3b8;
        --placeholder: #64748b;
        --primary: #14b8a6;
        --primary-foreground: #042f2e;
        --accent: #1e293b;
        --link: #2dd4bf;
        --success: #4ade80;
        --warning: #fbbf24;
        --error: #f87171;
        --chart-1: #14b8a6;
        --chart-2: #38bdf8;
        --chart-3: #fbbf24;
        --chart-4: #818cf8;
        --chart-5: #f87171;
      }
    }
"""


def build() -> None:
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    html = ARTIFACT_TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("<style>", f"<style>{STANDALONE_THEME_CSS}", 1)
    out = WEB_DIR / "index.html"
    out.write_text(html, encoding="utf-8")
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    print(
        f"Built {out} ({data['stats']['total_models']} models, "
        f"{data['stats']['total_github_stars']:,} stars, "
        f"{data['stats']['total_hf_downloads_30d']:,} HF dl/30d)."
    )


if __name__ == "__main__":
    build()
