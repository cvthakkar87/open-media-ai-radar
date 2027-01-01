#!/usr/bin/env python3
"""
Open Voice & Video AI Radar — Programmatic Multi-Page SEO Static Site Generator

Reads data/radar_data.json (produced by the 4-agent pipeline) and generates a complete,
interlinked static site under site/:
  - /index.html                                  (Interactive Radar Homepage)
  - /models/<model>/index.html                   (18 Model Dossier Pages + SoftwareApplication JSON-LD)
  - /can-it-run/<device>/<model>/index.html      (108 "Can [Mac/GPU] run [Model]?" Pages + FAQPage JSON-LD)
  - /hardware/<device>/index.html                (6 "Best Voice & Video AI for [Device]" Hub Pages)
  - /compare/<modelA>-vs-<modelB>/index.html     (58 "[Model A] vs [Model B]" Pages + FAQPage JSON-LD)
  - /category/<category>/index.html              (5 Category Hub Pages)
  - /compare/index.html, /hardware/index.html, /papers/index.html
  - /sitemap.xml & /robots.txt

Zero external dependencies (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import html
import itertools
import json
import os
import re
import shutil
import urllib.parse
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_JSON = ROOT / "data" / "radar_data.json"
MONETIZATION_JSON = ROOT / "monetization.json"
CSS_SRC = ROOT / "templates" / "styles.css"
ICONS_DIR = ROOT / "templates" / "icons"
SITE_DIR = ROOT / "site"

SITE_NAME = "Open Voice & Video AI Radar"
TODAY_ISO = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
YEAR = dt.datetime.now(dt.timezone.utc).strftime("%Y")
CSS_VERSION = hashlib.sha256(CSS_SRC.read_bytes()).hexdigest()[:10] if CSS_SRC.exists() else TODAY_ISO


def load_monetization_config() -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if MONETIZATION_JSON.exists():
        cfg = json.loads(MONETIZATION_JSON.read_text(encoding="utf-8"))
    # Allow GitHub Actions / hosting env vars to override without editing files
    if os.getenv("SITE_URL"):
        cfg["site_url"] = os.getenv("SITE_URL")
    seo = cfg.setdefault("seo", {})
    if os.getenv("INDEX_LONG_TAIL") is not None and os.getenv("INDEX_LONG_TAIL") != "":
        seo["index_long_tail_pages"] = os.getenv("INDEX_LONG_TAIL", "").strip().lower() in ("1", "true", "yes")
    ads = cfg.setdefault("ads", {})
    if os.getenv("ADSENSE_PUB_ID"):
        ads["adsense_publisher_id"] = os.getenv("ADSENSE_PUB_ID")
    if os.getenv("ADSENSE_SLOT_INLINE"):
        ads["adsense_slot_inline"] = os.getenv("ADSENSE_SLOT_INLINE")
    if os.getenv("CARBON_SERVE_ID"):
        ads["carbon_serve_id"] = os.getenv("CARBON_SERVE_ID")
    aff = cfg.setdefault("affiliates", {})
    if os.getenv("AMAZON_TAG"):
        amz = aff.setdefault("amazon", {})
        amz["associate_tag"] = os.getenv("AMAZON_TAG")
        amz["enabled"] = True
    if os.getenv("RUNPOD_AFFILIATE_URL"):
        aff.setdefault("cloud_gpu", {})["primary_url"] = os.getenv("RUNPOD_AFFILIATE_URL")
    return cfg


MONETIZATION = load_monetization_config()
SITE_URL = (MONETIZATION.get("site_url") or "https://voicevideoradar.com").rstrip("/")
CONTACT_EMAIL = MONETIZATION.get("contact_email") or "hello@voicevideoradar.com"
GITHUB_REPO = (MONETIZATION.get("github_repo") or "cvthakkar87/open-media-ai-radar").strip("/")
INDEX_LONG_TAIL = bool((MONETIZATION.get("seo") or {}).get("index_long_tail_pages", False))
EDITORIAL_DISCLOSURE = (
    MONETIZATION.get("editorial_disclosure")
    or "Sponsor placements and referral links never influence model rankings, momentum scores, or license verdicts."
)

DEVICES = [
    {
        "key": "cpu",
        "slug": "cpu-laptop",
        "name": "CPU-Only Laptop",
        "short": "CPU Laptop",
        "spec": "8–16 GB System RAM · No Dedicated GPU",
        "upgrade_note": "Add an 8–16 GB NVIDIA GPU or run on a ~$0.20/hr Cloud GPU for heavy voice cloning and video generation.",
    },
    {
        "key": "mac16",
        "slug": "macbook-16gb",
        "name": "MacBook M1–M5 (16 GB RAM)",
        "short": "MacBook 16GB",
        "spec": "16 GB Apple Silicon Unified Memory",
        "upgrade_note": "16 GB Macs run most TTS, STT, and quantized voice cloning models smoothly, while 14B+ video models require 32 GB+ or Cloud GPUs.",
    },
    {
        "key": "mac32",
        "slug": "mac-studio-32gb",
        "name": "MacBook Pro / Mac Studio (32 GB+ RAM)",
        "short": "Mac 32GB+",
        "spec": "32 GB+ Apple Silicon Unified Memory",
        "upgrade_note": "32 GB+ Apple Silicon handles virtually all open voice/audio models smoothly and runs quantized 5B–14B video models via MLX/MPS.",
    },
    {
        "key": "rtx8",
        "slug": "rtx-4060-8gb",
        "name": "RTX 4060 / 8 GB VRAM GPU",
        "short": "RTX 8GB",
        "spec": "8 GB Dedicated NVIDIA VRAM (RTX 3060 / 4060 / 5060)",
        "upgrade_note": "8 GB VRAM runs nearly every open TTS, STT, and voice cloning model locally; video models generally need 12–24 GB VRAM or cloud GPUs.",
    },
    {
        "key": "rtx16",
        "slug": "rtx-4080-16gb",
        "name": "RTX 4080 / 16 GB VRAM GPU",
        "short": "RTX 16GB",
        "spec": "16 GB Dedicated NVIDIA VRAM (RTX 4070 Ti Super / 4080 / 5070 Ti)",
        "upgrade_note": "16 GB VRAM is the consumer sweet spot—smooth across all voice/audio models and capable of quantized LTX-Video, HunyuanVideo, and Wan 2.2.",
    },
    {
        "key": "rtx24",
        "slug": "rtx-4090-24gb",
        "name": "RTX 4090 / 24 GB+ GPU",
        "short": "RTX 24GB+",
        "spec": "24–32 GB Dedicated NVIDIA VRAM (RTX 3090 / 4090 / 5090 / L40S)",
        "upgrade_note": "24 GB+ VRAM unlocks smooth local inference across almost every open-source voice and video foundation model in ComfyUI.",
    },
]

CATEGORY_SLUGS = {
    "Video Generation": "video-generation",
    "Text-to-Speech": "text-to-speech",
    "Voice Cloning": "voice-cloning",
    "Speech-to-Text": "speech-to-text",
    "Speech-to-Speech": "speech-to-speech",
    "Music & Audio Gen": "music-audio-gen",
}

GUIDE_RANKING_RULE_DESC = (
    "Commercial-Safe verdict required for safe picks (permissive code + weights, zero geo or revenue caps); "
    "ranked by verified hardware floor first, then 30-day Hugging Face downloads, then GitHub stars, then lower VRAM floor."
)

COMPARISON_GUIDES = [
    {
        "slug": "best-open-source-elevenlabs-alternatives",
        "title": f"Best Open-Source ElevenLabs Alternatives ({YEAR}): License & Hardware Compared",
        "short_title": "Best Open-Source ElevenLabs Alternatives",
        "description": (
            "Rule-ranked comparison of open-source voice cloning and text-to-speech alternatives to ElevenLabs, "
            "audited for commercial-safe licenses, local Mac/GPU VRAM floors, and non-commercial weight traps."
        ),
        "categories": ["Voice Cloning", "Text-to-Speech"],
        "main_job_category": "Voice Cloning",
        "main_job_label": "Best commercial-safe for voice cloning",
        "main_job_prefer_streaming": False,
        "low_hw_max_vram": 8,
        "max_featured": 7,
        "max_safe_featured": 5,
    },
    {
        "slug": "commercial-safe-local-video-models",
        "title": f"Commercial-Safe Local Video Models ({YEAR}): Which Ones Can You Legally Sell With?",
        "short_title": "Commercial-Safe Local Video Models",
        "description": (
            "Which open-source local video generation models can you legally sell with? Side-by-side license audit "
            "separating commercial-safe Apache-2.0 weights from revenue caps, geographic bans, and non-commercial traps."
        ),
        "categories": ["Video Generation"],
        "main_job_category": "Video Generation",
        "main_job_label": "Best commercial-safe for local video generation",
        "main_job_prefer_streaming": False,
        "low_hw_max_vram": 8,
        "max_featured": 7,
        "max_safe_featured": 5,
    },
    {
        "slug": "best-open-source-deepgram-alternatives",
        "title": f"Best Open-Source Deepgram Alternatives ({YEAR}): Local Speech-to-Text Compared",
        "short_title": "Best Open-Source Deepgram Alternatives",
        "description": (
            "Compare commercial-safe open-source speech-to-text alternatives to Deepgram by verified license terms, "
            "CPU and GPU VRAM floors, and live 30-day Hugging Face adoption."
        ),
        "categories": ["Speech-to-Text"],
        "main_job_category": "Speech-to-Text",
        "main_job_label": "Best commercial-safe for realtime / streaming transcription",
        "main_job_prefer_streaming": True,
        "low_hw_max_vram": 8,
        "max_featured": 8,
        "max_safe_featured": 7,
    },
]


def esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def fmt_num(n: int | None) -> str:
    if not n:
        return "Not verified yet"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def fmt_stars(gh: dict[str, Any]) -> str:
    stars = int(gh.get("stars") or 0)
    if stars > 0:
        return f"{stars:,}"
    return "Not verified yet"


def fmt_vram_floor(m: dict[str, Any]) -> str:
    min_v = m.get("min_vram_gb")
    if min_v is None:
        return "Not verified yet"
    if min_v == 0:
        return "CPU / 0 GB"
    return f"{min_v} GB min"


def fmt_vram_pair(m: dict[str, Any]) -> str:
    min_v = m.get("min_vram_gb")
    rec_v = m.get("recommended_vram_gb")
    if min_v is None or rec_v is None:
        return "Not verified yet"
    return f"{min_v} / {rec_v} GB"


def fmt_mac_ram(m: dict[str, Any]) -> str:
    mac_r = m.get("mac_ram_gb")
    if mac_r is None:
        return "Mac RAM: Not verified yet"
    return f"Mac {mac_r} GB+"


def get_license_source_url(m: dict[str, Any]) -> str:
    url = (m.get("license_source_url") or "").strip()
    if url.startswith("https://"):
        return url
    if m.get("huggingface_id"):
        return f"https://huggingface.co/{m['huggingface_id']}/blob/main/README.md"
    if m.get("github_repo"):
        return f"https://github.com/{m['github_repo']}/blob/HEAD/LICENSE"
    return f"{SITE_URL}/about/"


def license_badge(status: str) -> tuple[str, str]:
    if status == "commercial_safe":
        return "Commercial-Safe (US & EU)", "badge-success"
    if status == "needs_review":
        return "Needs Review", "badge-warning"
    if status == "geo_or_revenue_cap":
        return "Geo / Revenue Cap", "badge-warning"
    if status == "split_non_commercial":
        return "Split: Non-Commercial Weights", "badge-danger"
    return "Legacy Non-Commercial Trap", "badge-danger"


def render_license_verdict(m: dict[str, Any], show_licenses: bool = True) -> str:
    lbl, cls = license_badge(m["commercial_status"])
    src_url = get_license_source_url(m)
    checked = m.get("license_checked_at") or TODAY_ISO
    lic_line = ""
    if show_licenses:
        code_l = m.get("code_license") or "Not verified yet"
        weights_l = m.get("weights_license") or "Not verified yet"
        lic_line = f'<div class="lic-meta">{esc(code_l)} / {esc(str(weights_l)[:34])}</div>'
    return (
        f'<span class="badge {cls}">{esc(lbl)}</span>'
        f"{lic_line}"
        f'<div class="lic-meta">'
        f'<a href="{esc(src_url)}" target="_blank" rel="noopener">Official LICENSE &nearr;</a>'
        f" &middot; Checked: {esc(checked)}</div>"
    )


def fit_info(fit: str) -> tuple[str, str, str, str]:
    if fit == "smooth":
        return (
            "YES — Runs Smoothly",
            "badge-success",
            "verdict-smooth",
            "Fits comfortably within available memory at full or standard precision with fast local generation.",
        )
    if fit == "tight":
        return (
            "YES — Tight (Quantized / Offload)",
            "badge-warning",
            "verdict-tight",
            "Can run locally using 4-bit/FP8 quantization, CPU offload, or smaller checkpoints. Close heavy apps first.",
        )
    if fit == "unknown":
        return (
            "Not verified yet",
            "badge-neutral",
            "verdict-unknown",
            "Verified parameter count or VRAM floor is not yet available from the official model card. Check the official repository before downloading.",
        )
    return (
        "NO — Needs Cloud GPU",
        "badge-danger",
        "verdict-cloud",
        "Exceeds local memory limits for practical inference. Use a pay-per-minute cloud GPU or pick a lighter alternative below.",
    )


def json_ld_script(obj: dict[str, Any]) -> str:
    return f'<script type="application/ld+json">{json.dumps(obj, ensure_ascii=False)}</script>'


def render_head_ad_script() -> str:
    ads = MONETIZATION.get("ads") or {}
    pub_id = (ads.get("adsense_publisher_id") or "").strip()
    if pub_id:
        return (
            f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={esc(pub_id)}" '
            f'crossorigin="anonymous"></script>'
        )
    return ""


def render_ad_slot(slot_key: str = "adsense_slot_inline") -> str:
    ads = MONETIZATION.get("ads") or {}
    provider = ads.get("provider", "adsense")
    pub_id = (ads.get("adsense_publisher_id") or "").strip()
    slot_id = (ads.get(slot_key) or "").strip()
    if provider == "adsense" and pub_id and slot_id:
        return (
            f'<div class="ad-slot">'
            f'<ins class="adsbygoogle" style="display:block;width:100%" data-ad-client="{esc(pub_id)}" '
            f'data-ad-slot="{esc(slot_id)}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            f'<script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script>'
            f"</div>"
        )
    carbon_serve = (ads.get("carbon_serve_id") or "").strip()
    carbon_place = (ads.get("carbon_placement") or "").strip()
    if provider == "carbon" and carbon_serve and carbon_place:
        return (
            f'<div class="ad-slot">'
            f'<script async type="text/javascript" '
            f'src="https://cdn.carbonads.com/carbon.js?serve={esc(carbon_serve)}&placement={esc(carbon_place)}" '
            f'id="_carbonads_js"></script></div>'
        )
    return ""


def render_cloud_affiliate_card(model_name: str, cloud_tier: str) -> str:
    aff = MONETIZATION.get("affiliates") or {}
    if not aff.get("enabled", True):
        return ""
    cg = aff.get("cloud_gpu") or {}
    p_name = (cg.get("primary_name") or "Vast.ai Spot GPUs").strip()
    p_url = (cg.get("primary_url") or "https://vast.ai/").strip()
    s_name = (cg.get("secondary_name") or "").strip()
    s_url = (cg.get("secondary_url") or "").strip()
    disc = aff.get("disclosure_short", "Affiliate link: may earn a commission at no extra cost to you.")
    secondary_btn = (
        f'<a class="btn" href="{esc(s_url)}" target="_blank" rel="sponsored noopener">{esc(s_name)}</a>'
        if s_name and s_url
        else ""
    )
    return f"""
    <div class="sponsor-slot">
      <div>
        <strong>Run {esc(model_name)} without buying a GPU:</strong> <span class="mono">{esc(cloud_tier)}</span>
        <div class="sponsor-meta">{esc(disc)}</div>
      </div>
      <div class="btn-row" style="margin-top:0;">
        <a class="btn btn-primary" href="{esc(p_url)}" target="_blank" rel="sponsored noopener">Launch on {esc(p_name)} &rarr;</a>
        {secondary_btn}
      </div>
    </div>
    """


def render_hardware_upgrade_card(device_key: str) -> str:
    aff = MONETIZATION.get("affiliates") or {}
    if not aff.get("enabled", True):
        return ""
    amz = aff.get("amazon") or {}
    if not amz.get("enabled", False):
        return ""
    tag = (amz.get("associate_tag") or "").strip()
    rec = (amz.get("hardware_recommendations") or {}).get(device_key)
    if not rec:
        return ""
    amz_url = f"https://www.amazon.com/s?k={rec['query']}" + (f"&tag={tag}" if tag else "")
    disc = aff.get("disclosure_short", "Affiliate disclosure: As an Amazon Associate we earn from qualifying purchases.")
    return f"""
    <div class="sponsor-slot">
      <div>
        <strong>Recommended Local Hardware Upgrade:</strong> {esc(rec['label'])}
        <div class="sponsor-meta">{esc(disc)}</div>
      </div>
      <a class="btn btn-primary" href="{esc(amz_url)}" target="_blank" rel="sponsored noopener">Check Prices on Amazon &rarr;</a>
    </div>
    """


def render_flag_error_bar(subject: str, rel_path: str, is_auto_estimated: bool = False) -> str:
    issue_title = urllib.parse.quote(f"[Correction] {subject}")
    issue_body = urllib.parse.quote(
        f"**Page:** {SITE_URL}{rel_path}\n"
        f"**Subject:** {subject}\n\n"
        f"### What needs correction?\n"
        f"- [ ] VRAM / Mac RAM estimate is inaccurate\n"
        f"- [ ] License or commercial status changed\n"
        f"- [ ] Broken repository / paper link or newer checkpoint\n\n"
        f"**Details / Source URL:**\n"
    )
    issue_url = f"https://github.com/{GITHUB_REPO}/issues/new?title={issue_title}&body={issue_body}"
    prov = (
        '<span class="badge badge-warning">Heuristic Auto-Estimate</span> '
        "VRAM and license fields were auto-extracted from the Hugging Face model card."
        if is_auto_estimated
        else '<span class="badge badge-neutral">Curated Spec</span> '
        "VRAM and license specs are audited from public repository docs and community reports."
    )
    return f"""
    <div class="flag-bar">
      <div>{prov} Spot a newer checkpoint, wrong VRAM math, or license update?</div>
      <a class="btn" href="{esc(issue_url)}" target="_blank" rel="noopener">Flag an Error on GitHub &rarr;</a>
    </div>
    """


def build_quantization_vram_table(m: dict[str, Any]) -> str:
    min_v = m.get("min_vram_gb")
    rec_v = m.get("recommended_vram_gb")
    mac_r = m.get("mac_ram_gb")
    params_b = m.get("estimated_params_b")

    if min_v is None or rec_v is None or mac_r is None:
        src_url = get_license_source_url(m)
        return f"""
        <h2>VRAM &amp; RAM Requirements <span class="badge badge-neutral" style="vertical-align:middle;margin-left:6px;">Not verified yet</span></h2>
        <div class="card">
          <p style="margin:0;color:var(--muted);">
            <strong>Not verified yet.</strong> No verified <code>safetensors</code> parameter count or curated VRAM benchmark is published for this model yet. We do not guess hardware requirements—check the <a href="{esc(src_url)}" target="_blank" rel="noopener">official model card &nearr;</a> or flag a real benchmark via GitHub below.
          </p>
        </div>
        """

    if min_v == 0:
        fp16_v = "2–4 GB VRAM (or CPU RAM)"
        fp8_v = "1–2 GB VRAM (or CPU)"
        q4_v = "< 1 GB RAM (CPU-only)"
    else:
        fp16_est = max(rec_v, int(round(params_b * 2.4))) if params_b else max(rec_v, int(round(min_v * 1.8)))
        fp8_est = max(min_v, int(round(fp16_est * 0.58)))
        q4_est = max(2, min_v)
        fp16_v = f"~{fp16_est} GB VRAM"
        fp8_v = f"~{fp8_est} GB VRAM"
        q4_v = f"~{q4_est} GB VRAM (with offload)" if q4_est >= 8 else f"~{q4_est} GB VRAM"

    prov_label = m.get("vram_source") or ("Heuristic Auto-Estimate" if m.get("auto_discovered") else "Curated Baseline Estimate")
    comfy_txt = "Supported (GGUF / FP8 nodes available)" if m.get("supports_comfyui") else "Python / CLI / vLLM runtime"
    return f"""
    <h2>Quantization-Adjusted VRAM &amp; RAM Breakdown <span class="badge badge-neutral" style="vertical-align:middle;margin-left:6px;">{esc(prov_label)}</span></h2>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead>
          <tr>
            <th>Precision / Format</th>
            <th>Estimated NVIDIA VRAM</th>
            <th>Apple Silicon Unified RAM</th>
            <th>Best For</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><strong>FP16 / BF16 (Full Weights)</strong></td>
            <td class="mono" data-label="NVIDIA VRAM">{esc(fp16_v)}</td>
            <td class="mono" data-label="Mac Unified RAM">{max(mac_r, 16)} GB+</td>
            <td data-label="Best For">Maximum quality; cloud GPUs ({esc(m['cloud_gpu_tier'])}) or 24 GB+ local cards</td>
          </tr>
          <tr>
            <td><strong>FP8 / Int8 Quantized</strong></td>
            <td class="mono" data-label="NVIDIA VRAM">{esc(fp8_v)}</td>
            <td class="mono" data-label="Mac Unified RAM">{mac_r} GB+</td>
            <td data-label="Best For">Near-lossless consumer sweet spot ({esc(comfy_txt)})</td>
          </tr>
          <tr>
            <td><strong>Q4 / GGUF + CPU Offload</strong></td>
            <td class="mono" data-label="NVIDIA VRAM">{esc(q4_v)}</td>
            <td class="mono" data-label="Mac Unified RAM">{max(8, min(mac_r, 16))} GB+</td>
            <td data-label="Best For">Minimum local floor on consumer laptops &amp; 8–16 GB cards (slower generation)</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="disclosure-note">Note: Actual VRAM scales with context length, audio duration, video resolution, and frame count. Treat values above as practical planning baselines.</p>
    """


def build_quickstart_block(m: dict[str, Any]) -> str:
    hf_id = m.get("huggingface_id")
    gh_repo = m.get("github_repo")
    lines = []
    if hf_id:
        lines.append("# 1. Download official weights via Hugging Face CLI")
        lines.append("pip install -U huggingface_hub")
        lines.append(f"huggingface-cli download {hf_id} --local-dir ./{m['slug']}")
    if gh_repo:
        if lines:
            lines.append("")
        lines.append("# 2. Clone official inference repository")
        lines.append(f"git clone https://github.com/{gh_repo}.git")
    if m.get("supports_comfyui"):
        lines.append("")
        lines.append("# ComfyUI tip: place quantized FP8/GGUF weights in ComfyUI/models/ and restart ComfyUI.")
    snippet = "\n".join(lines) if lines else "# Visit official model page for installation instructions."
    code_id = f"qs-{m['slug']}"
    return f"""
    <h2>Quickstart Commands</h2>
    <div class="code-box">
      <div class="code-head">
        <span>bash · local download &amp; setup</span>
        <button type="button" class="code-copy" onclick="const t=document.getElementById('{esc(code_id)}').innerText;navigator.clipboard.writeText(t);this.innerText='Copied!';setTimeout(()=>this.innerText='Copy',1500);">Copy</button>
      </div>
      <pre id="{esc(code_id)}">{esc(snippet)}</pre>
    </div>
    """


def render_beehiiv_embed() -> str:
    nl = MONETIZATION.get("newsletter") or {}
    connected = bool(nl.get("connected"))
    provider = (nl.get("provider") or "").strip().lower()
    form_id = (nl.get("beehiiv_form_id") or "").strip()
    loader_url = (nl.get("beehiiv_loader_url") or "https://subscribe-forms.beehiiv.com/v3/loader.js").strip()
    fallback_url = (nl.get("fallback_subscribe_url") or "").strip()
    if connected and provider == "beehiiv" and form_id:
        fallback_link = (
            f'<noscript><a class="btn btn-primary" href="{esc(fallback_url)}" target="_blank" rel="noopener">Subscribe on beehiiv &rarr;</a></noscript>'
            if fallback_url
            else ""
        )
        return (
            f'<div class="newsletter-embed" data-beehiiv-widget="true">'
            f'<script async src="{esc(loader_url)}" data-beehiiv-form="{esc(form_id)}"></script>'
            f"{fallback_link}"
            f"</div>"
        )
    if connected and fallback_url:
        return (
            f'<div class="btn-row" style="margin-top:0;">'
            f'<a class="btn btn-primary" href="{esc(fallback_url)}" target="_blank" rel="noopener">Subscribe Free &rarr;</a>'
            f"</div>"
        )
    return ""


def render_newsletter_section(
    root_prefix: str = "",
    headline: str | None = None,
    subcopy: str | None = None,
) -> str:
    nl = MONETIZATION.get("newsletter") or {}
    hl = headline or nl.get("headline") or "New commercial-safe models, once a week. No spam."
    pub_name = nl.get("publication_name") or "VoiceVideoRadar Weekly"
    connected = bool(nl.get("connected"))
    embed_html = render_beehiiv_embed()
    privacy_href = f"{root_prefix}privacy/"
    sub_html = (
        f'{esc(subcopy)} (<a href="{esc(privacy_href)}">Privacy Policy</a>).'
        if subcopy
        else f'One concise email summarizing newly audited Apache-2.0 / MIT voice, video, and music drops plus license changes. Processed by beehiiv; unsubscribe in any email (<a href="{esc(privacy_href)}">Privacy Policy</a>).'
    )
    if connected and embed_html:
        return f"""
        <section id="newsletter" class="newsletter-card" aria-label="Weekly Email Digest">
          <div class="newsletter-card-header">
            <div class="kpi-label">{esc(pub_name)}</div>
            <h2 style="margin:6px 0 4px;">{esc(hl)}</h2>
            <div style="font-size:13.5px;color:var(--muted);">{sub_html}</div>
          </div>
          {embed_html}
        </section>
        """
    action_url = (nl.get("form_action_url") or "").strip()
    if connected and action_url:
        return f"""
        <section id="newsletter" class="newsletter-card" aria-label="Weekly Email Digest">
          <div class="newsletter-card-header">
            <div class="kpi-label">{esc(pub_name)}</div>
            <h2 style="margin:6px 0 4px;">{esc(hl)}</h2>
            <div style="font-size:13.5px;color:var(--muted);">{sub_html}</div>
          </div>
          <form class="newsletter-form" action="{esc(action_url)}" method="post" target="_blank">
            <input type="email" name="email" placeholder="you@example.com" required aria-label="Email address" />
            <button type="submit" class="btn btn-primary">Subscribe Free &rarr;</button>
          </form>
        </section>
        """
    # Honest non-fake fallback when no email provider is connected yet
    mailto_nl = f"mailto:{CONTACT_EMAIL}?subject=" + urllib.parse.quote("Weekly Digest — VoiceVideoRadar")
    return f"""
    <section id="newsletter" class="newsletter-card" aria-label="Weekly Email Digest">
      <div class="newsletter-card-header">
        <div class="kpi-label">{esc(pub_name)}</div>
        <h2 style="margin:6px 0 4px;">{esc(hl)}</h2>
        <div style="font-size:13.5px;color:var(--muted);">Automated weekly signup is launching soon (no email provider connected yet—we don't use fake forms). Email us to join the early list or watch our GitHub repo for daily updates.</div>
      </div>
      <div class="btn-row" style="margin-top:0;justify-content:center;">
        <a class="btn btn-primary" href="{esc(mailto_nl)}">Join Early via Email &rarr;</a>
        <a class="btn" href="https://github.com/{esc(GITHUB_REPO)}" target="_blank" rel="noopener">Watch GitHub Diffs</a>
      </div>
    </section>
    """


_INLINE_NEWSLETTER_PREFIXES = (
    "/guides/",
    "/api-pricing/",
    "/deprecations/",
    "/calculators/",
    "/alternatives/",
    "/licenses/",
)
_INLINE_NEWSLETTER_EXACT = {
    "/",
    "/hardware/rtx-3060-12gb/",
    "/compare/elevenlabs-vs-deepgram-vs-cartesia/",
    "/compare/fal-vs-replicate-video-pricing/",
    "/compare/kling-vs-veo-vs-runway-pricing/",
}


def render_footer_newsletter(rel_path: str, root_prefix: str) -> str:
    nl = MONETIZATION.get("newsletter") or {}
    if not nl.get("connected"):
        return ""
    headline = nl.get("headline") or "New commercial-safe models, once a week. No spam."
    pub_name = nl.get("publication_name") or "VoiceVideoRadar Weekly"
    if rel_path in _INLINE_NEWSLETTER_EXACT or rel_path.startswith(_INLINE_NEWSLETTER_PREFIXES):
        return f"""
        <div class="footer-newsletter">
          <div class="footer-newsletter-copy">
            <strong>{esc(pub_name)}</strong> — {esc(headline)}
          </div>
          <a class="btn" href="#newsletter">Subscribe above &uarr;</a>
        </div>
        """
    embed_html = render_beehiiv_embed()
    if not embed_html:
        return ""
    return f"""
    <div class="footer-newsletter" aria-label="Weekly Newsletter Signup">
      <div class="footer-newsletter-copy">
        <strong>{esc(pub_name)}</strong><br />
        <span>{esc(headline)} Unsubscribe anytime (<a href="{esc(root_prefix)}privacy/">Privacy Policy</a>).</span>
      </div>
      {embed_html}
    </div>
    """


def render_page(
    *,
    rel_path: str,
    title: str,
    description: str,
    body_html: str,
    breadcrumbs: list[tuple[str, str]] | None = None,
    extra_json_ld: list[dict[str, Any]] | None = None,
    extra_scripts: str = "",
    noindex: bool = False,
    footer_checked_date: str | None = None,
) -> str:
    canonical = f"{SITE_URL}{rel_path}"
    depth = rel_path.strip("/").count("/") + (1 if rel_path != "/" and not rel_path.endswith(".html") else 0)
    css_href = ("../" * depth) + f"assets/styles.css?v={CSS_VERSION}" if depth > 0 else f"assets/styles.css?v={CSS_VERSION}"
    root_prefix = ("../" * depth) if depth > 0 else ""

    ld_blocks: list[str] = []
    if breadcrumbs:
        bc_items = []
        for idx, (label, href) in enumerate(breadcrumbs, 1):
            bc_items.append(
                {
                    "@type": "ListItem",
                    "position": idx,
                    "name": label,
                    "item": f"{SITE_URL}{href}",
                }
            )
        ld_blocks.append(
            json_ld_script(
                {
                    "@context": "https://schema.org",
                    "@type": "BreadcrumbList",
                    "itemListElement": bc_items,
                }
            )
        )
    if extra_json_ld:
        for obj in extra_json_ld:
            ld_blocks.append(json_ld_script(obj))

    bc_html = ""
    if breadcrumbs:
        parts = []
        for idx, (label, href) in enumerate(breadcrumbs):
            if idx < len(breadcrumbs) - 1:
                local_href = root_prefix + href.lstrip("/")
                parts.append(f'<a href="{esc(local_href or "./")}">{esc(label)}</a>')
                parts.append("<span>/</span>")
            else:
                parts.append(f'<span>{esc(label)}</span>')
        bc_html = f'<nav class="breadcrumbs" aria-label="Breadcrumb">{"".join(parts)}</nav>'

    head_ad = render_head_ad_script()
    robots_meta = '<meta name="robots" content="noindex, follow" />' if noindex else '<meta name="robots" content="index, follow" />'
    footer_nl = render_footer_newsletter(rel_path, root_prefix)
    footer_chk = footer_checked_date or TODAY_ISO

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}" />
  {robots_meta}
  <link rel="canonical" href="{esc(canonical)}" />
  <link rel="alternate" type="application/rss+xml" title="VoiceVideoRadar Price &amp; Deprecation Changes" href="{esc(SITE_URL)}/feed/changes.xml" />
  <meta property="og:title" content="{esc(title)}" />
  <meta property="og:description" content="{esc(description)}" />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="{esc(canonical)}" />
  <meta name="twitter:card" content="summary" />
  <link rel="icon" href="/favicon.ico" sizes="48x48" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="icon" href="/favicon-96x96.png" type="image/png" sizes="96x96" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" sizes="180x180" />
  <link rel="manifest" href="/site.webmanifest" />
  <meta name="theme-color" content="#0f766e" />
  <meta property="og:image" content="{esc(SITE_URL)}/assets/logo-512.png" />
  <meta name="twitter:image" content="{esc(SITE_URL)}/assets/logo-512.png" />
  <link rel="stylesheet" href="{esc(css_href)}" />
  {head_ad}
  {"".join(ld_blocks)}
</head>
<body>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand" href="{esc(root_prefix or './')}"><img src="/favicon.svg" alt="" width="24" height="24" class="brand-logo" />VoiceVideoRadar</a>
      <nav class="nav-links" aria-label="Primary Navigation">
        <a href="{esc(root_prefix or './')}">Local Models</a>
        <a href="{esc(root_prefix)}api-pricing/video/">Cloud APIs</a>
        <a href="{esc(root_prefix)}api-pricing/voice/">Voice APIs</a>
        <a href="{esc(root_prefix)}deprecations/">Deprecations</a>
        <a href="{esc(root_prefix)}calculators/local-vs-api/">Local vs. API</a>
        <a href="{esc(root_prefix)}sponsor/">Sponsor</a>
      </nav>
    </div>
  </header>
  <div class="container">
    {bc_html}
    <main>
      {body_html}
    </main>
  </div>
  <footer class="site-footer">
    <div class="container">
      {footer_nl}
      <div class="footer-grid">
        <div>
          <strong>VoiceVideoRadar</strong> (voicevideoradar.com) · Automated daily index of open-source Voice, Video &amp; Music AI models (Hugging Face, GitHub, arXiv).
          <br />{esc(EDITORIAL_DISCLOSURE)} Always verify official repository LICENSE files before commercial use. Checked: {esc(footer_chk)}.
        </div>
        <div>
          <a href="{esc(root_prefix)}about/">About</a> ·
          <a href="{esc(root_prefix)}privacy/">Privacy Policy</a> ·
          <a href="{esc(root_prefix)}contact/">Contact</a> ·
          <a href="{esc(root_prefix)}sponsor/">Sponsor</a> ·
          <a href="{esc(root_prefix)}sitemap.xml">Sitemap</a> ·
          <a href="{esc(root_prefix)}feed/changes.xml">RSS Changelog</a>
        </div>
      </div>
    </div>
  </footer>
  {extra_scripts}
</body>
</html>
"""


def write_html(
    rel_dir: str,
    content: str,
    sitemap_urls: list[tuple[Any, ...]],
    priority: str = "0.7",
    include_in_sitemap: bool = True,
    lastmod: str | None = None,
) -> None:
    if rel_dir == "/":
        out = SITE_DIR / "index.html"
        canonical_path = "/"
    else:
        clean = rel_dir.strip("/")
        out = SITE_DIR / clean / "index.html"
        canonical_path = f"/{clean}/"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    if include_in_sitemap:
        sitemap_urls.append((f"{SITE_URL}{canonical_path}", priority, lastmod or TODAY_ISO))


def build_comparison_pairs(models: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Generates meaningful intra-domain pairs (Video vs Video, Voice/TTS vs Voice/TTS, STT vs STT, Music vs Music)."""
    buckets: dict[str, list[dict[str, Any]]] = {"video": [], "voice": [], "stt": [], "music": []}
    for m in models:
        cat = m["category"]
        if cat == "Video Generation":
            buckets["video"].append(m)
        elif cat == "Speech-to-Text":
            buckets["stt"].append(m)
        elif cat == "Music & Audio Gen":
            buckets["music"].append(m)
        else:
            buckets["voice"].append(m)

    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for group in buckets.values():
        group_sorted = sorted(group, key=lambda x: x["slug"])
        for a, b in itertools.combinations(group_sorted, 2):
            pairs.append((a, b))
    return pairs


def generate_homepage(data: dict[str, Any], pairs: list[tuple[dict[str, Any], dict[str, Any]]], sitemap_urls: list[tuple[Any, ...]]) -> None:
    models = data["models"]
    stats = data["stats"]

    indexed_core_pages = 1 + len(models) + (len(DEVICES) + 1) + len(CATEGORY_SLUGS) + 1 + 4 + len(COMPARISON_GUIDES) + 16
    long_tail_pages = (len(models) * len(DEVICES)) + (len(pairs) + 1)
    total_seo_pages = indexed_core_pages + long_tail_pages
    auto_count = stats.get("auto_discovered_count", sum(1 for m in models if m.get("auto_discovered")))

    pages_kpi_lbl = "SEO Pages Indexed" if INDEX_LONG_TAIL else "Indexed Core Guides"
    pages_kpi_val = f"{total_seo_pages:,}" if INDEX_LONG_TAIL else f"{indexed_core_pages:,}"
    pages_kpi_sub = (
        f"{len(models)*len(DEVICES)} fit · {len(pairs)} compare pages"
        if INDEX_LONG_TAIL
        else f"+{long_tail_pages:,} interactive fit &amp; compare views"
    )

    total_families = len(models)
    safe_count = sum(1 for m in models if m.get("commercial_status") == "commercial_safe")
    conditional_count = sum(1 for m in models if m.get("commercial_status") == "geo_or_revenue_cap")
    needs_review_count = sum(1 for m in models if m.get("commercial_status") == "needs_review")
    nc_trap_count = sum(
        1 for m in models if m.get("commercial_status") in ("split_non_commercial", "archived_non_commercial")
    )
    other_license_count = total_families - (safe_count + conditional_count + needs_review_count + nc_trap_count)

    breakdown_parts = [
        f"{safe_count} Commercial-Safe",
        f"{conditional_count} Conditional/Capped",
        f"{needs_review_count} Needs Review",
        f"{nc_trap_count} NC traps",
    ]
    if other_license_count > 0:
        breakdown_parts.append(f"{other_license_count} Other")
    breakdown_text = " · ".join(breakdown_parts)

    kpi_html = f"""
    <div class="grid grid-4" style="margin-bottom:20px;">
      <div class="card"><div class="kpi-label">HF Downloads (30d)</div><div class="kpi-value">{fmt_num(stats['total_hf_downloads_30d'])}</div><div class="kpi-sub">Live weight pulls across open repos</div></div>
      <div class="card"><div class="kpi-label">Model Families</div><div class="kpi-value">{total_families}</div><div class="kpi-sub">{stats.get('merged_variants_count', 0)} checkpoints grouped inside pages</div></div>
      <div class="card" data-license-breakdown="true"><div class="kpi-label">Commercial-Safe</div><div class="kpi-value">{safe_count} / {total_families}</div><div class="kpi-sub" data-license-counts="true">{breakdown_text}</div></div>
      <div class="card"><div class="kpi-label">{pages_kpi_lbl}</div><div class="kpi-value">{pages_kpi_val}</div><div class="kpi-sub">{pages_kpi_sub}</div></div>
    </div>
    """

    rows_html = []
    for m in models:
        gh = m["live_metrics"]["github"]
        hf = m["live_metrics"]["huggingface"]
        vram_txt = fmt_vram_floor(m)
        mac_txt = fmt_mac_ram(m)
        var_count = len(m.get("variants") or [])
        var_tag = f' <span class="badge badge-neutral" style="font-size:11px;padding:1px 6px;">+{var_count} variant{"s" if var_count != 1 else ""}</span>' if var_count else ""
        auto_tag = ' <span class="badge badge-neutral" style="font-size:11px;padding:1px 6px;">HF Auto</span>' if m.get("auto_discovered") else ""
        stars_disp = fmt_stars(gh)
        hf_disp = fmt_num(hf["downloads_30d"])
        hw_fit_map = m.get("hardware_fit") or {}
        fit_keys = ",".join(k for k, v in hw_fit_map.items() if v in ("smooth", "tight"))
        rows_html.append(
            f"""
            <tr data-search="{esc((m['name'] + ' ' + m['category'] + ' ' + m['replaces_saas'] + ' ' + str(m['code_license']) + ' ' + str(m['weights_license'])).lower())}"
                data-cat="{esc(m['category'])}"
                data-comm="{esc(m['commercial_status'])}"
                data-hw="{esc(fit_keys)}">
              <td>
                <a href="models/{m['slug']}/"><strong>{esc(m['name'])}</strong></a>{var_tag}{auto_tag}
                <div style="font-size:12px;color:var(--muted);">Replaces: {esc(m['replaces_saas'])}</div>
              </td>
              <td data-label="Category"><a href="category/{CATEGORY_SLUGS[m['category']]}/">{esc(m['category'])}</a></td>
              <td data-label="License Verdict">{render_license_verdict(m)}</td>
              <td class="mono" data-label="Hardware">{esc(vram_txt)}<div style="font-size:12px;color:var(--muted);font-family:var(--font-sans);">{esc(mac_txt)}</div></td>
              <td class="num" data-label="HF 30d">{esc(hf_disp)}</td>
              <td class="num" data-label="GitHub Stars">{esc(stars_disp)}</td>
              <td class="num" data-label="Score"><strong>{m['live_metrics']['momentum_score']}</strong></td>
              <td data-label="Quick Fit"><a href="can-it-run/macbook-16gb/{m['slug']}/">Mac 16GB?</a> &middot; <a href="can-it-run/rtx-4060-8gb/{m['slug']}/">RTX 8GB?</a></td>
            </tr>
            """
        )

    featured_cmp = pairs[:15]
    cmp_pills = "".join(
        f'<a class="pill-link" href="compare/{a["slug"]}-vs-{b["slug"]}/">{esc(a["name"])} vs {esc(b["name"])}</a>'
        for a, b in featured_cmp
    )

    body = f"""
    <section style="padding:24px 0 8px;">
      <h1>Find open-source voice and video AI you can legally sell with &mdash; and actually run on your Mac or GPU.</h1>
      <p class="lead">
        <strong>VoiceVideoRadar</strong> (voicevideoradar.com) is an automated daily directory of open-source voice, video, and music AI models audited from Hugging Face, GitHub, and arXiv. Every license verdict links to its official source file, ambiguous terms are flagged <strong>Needs Review</strong>, and missing benchmarks are labeled honestly instead of guessed.
      </p>
      {kpi_html}
    </section>

    <section class="start-here" aria-label="Start Here Guided Path">
      <div class="kpi-label">Start Here &mdash; 3 Quick Choices</div>
      <h2 style="margin:6px 0 4px;">Narrow down the right model in 10 seconds</h2>
      <div class="start-grid">
        <div>
          <div class="choice-label">1. What I want to make</div>
          <div class="choice-group" id="sh-cat">
            <button type="button" class="choice-pill active" data-val="ALL" data-slug="">Anything</button>
            <button type="button" class="choice-pill" data-val="Voice Cloning" data-slug="voice-cloning">Voice Cloning</button>
            <button type="button" class="choice-pill" data-val="Text-to-Speech" data-slug="text-to-speech">Text-to-Speech</button>
            <button type="button" class="choice-pill" data-val="Video Generation" data-slug="video-generation">Video</button>
            <button type="button" class="choice-pill" data-val="Music &amp; Audio Gen" data-slug="music-audio-gen">Music</button>
            <button type="button" class="choice-pill" data-val="Speech-to-Text" data-slug="speech-to-text">Speech-to-Text</button>
          </div>
        </div>
        <div>
          <div class="choice-label">2. My machine</div>
          <div class="choice-group" id="sh-hw">
            <button type="button" class="choice-pill active" data-val="cloud" data-slug="">Cloud / Any GPU</button>
            <button type="button" class="choice-pill" data-val="mac16" data-slug="macbook-16gb">Mac 16 GB</button>
            <button type="button" class="choice-pill" data-val="mac32" data-slug="mac-studio-32gb">Mac 32 GB+</button>
            <button type="button" class="choice-pill" data-val="rtx8" data-slug="rtx-4060-8gb">RTX 8 GB</button>
            <button type="button" class="choice-pill" data-val="rtx16" data-slug="rtx-4080-16gb">RTX 16 GB</button>
            <button type="button" class="choice-pill" data-val="rtx24" data-slug="rtx-4090-24gb">RTX 24 GB+</button>
            <button type="button" class="choice-pill" data-val="cpu" data-slug="cpu-laptop">CPU Laptop</button>
          </div>
        </div>
        <div>
          <div class="choice-label">3. Do I plan to sell with it?</div>
          <div class="choice-group" id="sh-sell">
            <button type="button" class="choice-pill active" data-val="1">Yes &mdash; Commercial-Safe Only</button>
            <button type="button" class="choice-pill" data-val="0">No / Personal &amp; Research</button>
          </div>
        </div>
      </div>
      <div class="start-results">
        <div id="sh-summary">Showing matching models below.</div>
        <div class="btn-row" style="margin-top:0;" id="sh-links">
          <a class="btn btn-primary" id="sh-jump-table" href="#model-index">Jump to Matching Models &darr;</a>
          <a class="btn" id="sh-cat-link" href="category/video-generation/" style="display:none;">Open Category Guide &rarr;</a>
          <a class="btn" id="sh-hw-link" href="hardware/">Open Hardware Hub &rarr;</a>
        </div>
      </div>
    </section>

    <section id="model-index">
      <h2>Live Open Model Index ({len(models)} Model Families)</h2>
      <div class="filter-bar">
        <input id="home-search" type="search" placeholder="Filter by model, 'ElevenLabs', 'Sora', 'Suno', Apache-2.0..." />
        <select id="home-cat">
          <option value="ALL">All Categories</option>
          {"".join(f'<option value="{esc(c)}">{esc(c)}</option>' for c in CATEGORY_SLUGS)}
        </select>
        <select id="home-hw">
          <option value="cloud">Any Machine / Cloud GPU</option>
          {"".join(f'<option value="{esc(d["key"])}">Fits {esc(d["short"])}</option>' for d in DEVICES)}
        </select>
        <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="home-comm" type="checkbox" checked /> Commercial-Safe Only
        </label>
      </div>
      <div class="table-wrap">
        <table class="responsive-cards">
          <thead>
            <tr>
              <th>Model &amp; Replaces</th>
              <th>Category</th>
              <th>License Verdict</th>
              <th>Hardware Floor</th>
              <th class="num">HF 30d</th>
              <th class="num">GitHub ★</th>
              <th class="num">Score</th>
              <th>Quick Fit Check</th>
            </tr>
          </thead>
          <tbody id="home-tbody">{"".join(rows_html)}</tbody>
        </table>
      </div>
    </section>

    {render_cloud_affiliate_card("Wan 2.2 or LTX-2.5", "RTX 4090 from ~$0.35/hr")}
    {render_newsletter_section()}
    {render_ad_slot("adsense_slot_inline")}

    <section aria-label="Cloud API Pricing & Deprecation Radar">
      <h2>Cloud API Pricing &amp; Deprecation Radar</h2>
      <div class="grid grid-4">
        <a class="card" href="api-pricing/video/" style="display:block;color:inherit;text-decoration:none;">
          <div class="kpi-label">USD / Min Video</div>
          <div style="font-weight:700;margin:6px 0 4px;">Video API Pricing</div>
          <div style="font-size:13px;color:var(--muted);">Kling, Veo, Seedance, Wan &amp; Runway &rarr;</div>
        </a>
        <a class="card" href="api-pricing/voice/" style="display:block;color:inherit;text-decoration:none;">
          <div class="kpi-label">USD / 10 Min Voice</div>
          <div style="font-weight:700;margin:6px 0 4px;">Voice &amp; STT APIs</div>
          <div style="font-size:13px;color:var(--muted);">ElevenLabs, Deepgram, Cartesia &amp; OpenAI &rarr;</div>
        </a>
        <a class="card" href="deprecations/" style="display:block;color:inherit;text-decoration:none;">
          <div class="kpi-label">Sunset Countdowns</div>
          <div style="font-weight:700;margin:6px 0 4px;">Deprecation Tracker</div>
          <div style="font-size:13px;color:var(--muted);">Retiring endpoints &amp; replacements &rarr;</div>
        </a>
        <a class="card" href="calculators/local-vs-api/" style="display:block;color:inherit;text-decoration:none;">
          <div class="kpi-label">Break-Even Math</div>
          <div style="font-weight:700;margin:6px 0 4px;">Local vs. Cloud API</div>
          <div style="font-size:13px;color:var(--muted);">Compare API vs RunPod vs buying GPU &rarr;</div>
        </a>
      </div>
    </section>

    <section aria-label="Comparison Guides">
      <h2>Comparison Guides</h2>
      <div class="grid grid-3">
        {"".join(
            f'<a class="card" href="guides/{esc(g["slug"])}/" style="display:block;color:inherit;text-decoration:none;">'
            f'<div class="kpi-label">{" · ".join(esc(c) for c in g["categories"])}</div>'
            f'<div style="font-weight:700;margin:6px 0 4px;">{esc(g["title"])}</div>'
            f'<div style="font-size:13px;color:var(--muted);">Rule-ranked license &amp; hardware breakdown &rarr;</div>'
            f'</a>'
            for g in COMPARISON_GUIDES
        )}
      </div>
    </section>

    <section>
      <h2>Popular Head-to-Head Comparisons</h2>
      <div class="pill-grid">{cmp_pills}</div>
      <div class="btn-row"><a class="btn" href="compare/">Browse All {len(pairs)} Comparisons &rarr;</a></div>
    </section>
    """

    script = """
    <script>
      (function(){
        const s = document.getElementById('home-search');
        const c = document.getElementById('home-cat');
        const hw = document.getElementById('home-hw');
        const cm = document.getElementById('home-comm');
        const rows = Array.from(document.querySelectorAll('#home-tbody tr'));
        const catBtns = Array.from(document.querySelectorAll('#sh-cat .choice-pill'));
        const hwBtns = Array.from(document.querySelectorAll('#sh-hw .choice-pill'));
        const sellBtns = Array.from(document.querySelectorAll('#sh-sell .choice-pill'));
        const summaryEl = document.getElementById('sh-summary');
        const catLink = document.getElementById('sh-cat-link');
        const hwLink = document.getElementById('sh-hw-link');
        const jumpLink = document.getElementById('sh-jump-table');

        function syncPills(){
          catBtns.forEach(b => b.classList.toggle('active', b.dataset.val === c.value));
          hwBtns.forEach(b => b.classList.toggle('active', b.dataset.val === hw.value));
          const sellVal = cm.checked ? '1' : '0';
          sellBtns.forEach(b => b.classList.toggle('active', b.dataset.val === sellVal));
        }

        function apply(){
          const q = (s.value || '').trim().toLowerCase();
          let shown = 0;
          rows.forEach(r => {
            const okQ = !q || r.dataset.search.includes(q);
            const okC = c.value === 'ALL' || r.dataset.cat === c.value;
            const okM = !cm.checked || r.dataset.comm === 'commercial_safe';
            const hwList = (r.dataset.hw || '').split(',').filter(Boolean);
            const okH = hw.value === 'cloud' || hwList.includes(hw.value);
            const vis = okQ && okC && okM && okH;
            r.style.display = vis ? '' : 'none';
            if (vis) shown++;
          });
          syncPills();
          const activeCat = catBtns.find(b => b.dataset.val === c.value);
          const activeHw = hwBtns.find(b => b.dataset.val === hw.value);
          const catSlug = activeCat ? activeCat.dataset.slug : '';
          const hwSlug = activeHw ? activeHw.dataset.slug : '';
          if (catSlug) {
            catLink.href = 'category/' + catSlug + '/';
            catLink.textContent = 'Open ' + activeCat.textContent + ' Page →';
            catLink.style.display = '';
          } else {
            catLink.style.display = 'none';
          }
          if (hwSlug) {
            hwLink.href = 'hardware/' + hwSlug + '/';
            hwLink.textContent = 'Open ' + activeHw.textContent + ' Hub →';
          } else {
            hwLink.href = 'hardware/';
            hwLink.textContent = 'Browse Hardware Hubs →';
          }
          const params = new URLSearchParams();
          if (c.value !== 'ALL') params.set('cat', c.value);
          if (hw.value !== 'cloud') params.set('hw', hw.value);
          params.set('sell', cm.checked ? '1' : '0');
          jumpLink.href = '?' + params.toString() + '#model-index';
          summaryEl.innerHTML = '<strong>' + shown + '</strong> matching model famil' + (shown === 1 ? 'y' : 'ies') + (cm.checked ? ' (Commercial-Safe only; Needs Review excluded).' : ' (including non-commercial & Needs Review).');
        }

        catBtns.forEach(b => b.addEventListener('click', () => { c.value = b.dataset.val; apply(); }));
        hwBtns.forEach(b => b.addEventListener('click', () => { hw.value = b.dataset.val; apply(); }));
        sellBtns.forEach(b => b.addEventListener('click', () => { cm.checked = (b.dataset.val === '1'); apply(); }));
        s.addEventListener('input', apply);
        c.addEventListener('change', apply);
        hw.addEventListener('change', apply);
        cm.addEventListener('change', apply);

        // Apply URL query parameters if user landed on a shared filtered link
        const qp = new URLSearchParams(window.location.search);
        if (qp.has('cat')) c.value = qp.get('cat');
        if (qp.has('hw')) hw.value = qp.get('hw');
        if (qp.has('sell')) cm.checked = qp.get('sell') === '1';
        apply();
      })();
    </script>
    """

    homepage_ld = [
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": "VoiceVideoRadar",
            "alternateName": ["Open Voice & Video AI Radar", "voicevideoradar.com"],
            "url": f"{SITE_URL}/",
            "description": "Automated daily index of open-source voice, video, and music AI models, commercial license audits, and local Mac/GPU hardware compatibility.",
        },
        {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": "VoiceVideoRadar",
            "alternateName": "Open Voice & Video AI Radar",
            "url": f"{SITE_URL}/",
            "description": "Independent automated directory auditing open-source voice, video, and music AI models for commercial licensing and local hardware compatibility.",
            "logo": {
                "@type": "ImageObject",
                "url": f"{SITE_URL}/assets/logo-512.png",
                "width": 512,
                "height": 512,
            },
            "sameAs": [f"https://github.com/{GITHUB_REPO}"],
        },
    ]

    html_doc = render_page(
        rel_path="/",
        title=f"VoiceVideoRadar ({YEAR}) — Open-Source Voice & Video AI License & Mac/GPU Index",
        description="VoiceVideoRadar (voicevideoradar.com) is an automated daily directory of open-source voice, video, and music AI models—audited for commercial-safe licenses and Mac/GPU hardware fit.",
        body_html=body,
        extra_json_ld=homepage_ld,
        extra_scripts=script,
    )
    write_html("/", html_doc, sitemap_urls, priority="1.0")


def generate_model_pages(
    models: list[dict[str, Any]],
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    sitemap_urls: list[tuple[str, str]],
    model_to_guides: dict[str, list[dict[str, Any]]] | None = None,
) -> None:
    model_to_guides = model_to_guides or {}
    for m in models:
        lbl, cls = license_badge(m["commercial_status"])
        gh = m["live_metrics"]["github"]
        hf = m["live_metrics"]["huggingface"]
        cat_slug = CATEGORY_SLUGS[m["category"]]

        hw_cards = []
        for d in DEVICES:
            f_label, f_cls, _, _ = fit_info(m["hardware_fit"][d["key"]])
            hw_cards.append(
                f"""
                <a class="card" href="../../can-it-run/{d['slug']}/{m['slug']}/" style="display:block;color:inherit;text-decoration:none;">
                  <div style="font-weight:600;margin-bottom:6px;">Can {esc(d['short'])} run {esc(m['name'])}?</div>
                  <span class="badge {f_cls}">{esc(f_label)}</span>
                  <div style="font-size:12px;color:var(--muted);margin-top:8px;">{esc(d['spec'])} &rarr;</div>
                </a>
                """
            )

        related_pairs = [
            (a, b) for a, b in pairs if a["slug"] == m["slug"] or b["slug"] == m["slug"]
        ]
        cmp_links = "".join(
            f'<a class="pill-link" href="../../compare/{a["slug"]}-vs-{b["slug"]}/">{esc(a["name"])} vs {esc(b["name"])}</a>'
            for a, b in related_pairs[:20]
        )

        features = [
            ("ComfyUI Ready", m["supports_comfyui"]),
            ("Zero-Shot Voice Cloning", m["supports_cloning"]),
            ("Low-Latency Streaming", m["supports_streaming"]),
            ("Synchronized Audio", m["supports_synced_audio"]),
        ]
        feat_pills = "".join(
            f'<span class="badge {"badge-success" if ok else "badge-neutral"}">{esc(name)}: {"Yes" if ok else "No"}</span>'
            for name, ok in features
        )

        repo_url = f"https://github.com/{m['github_repo']}" if m.get("github_repo") else f"https://huggingface.co/{m['huggingface_id']}"
        gh_btn = f'<a class="btn btn-primary" href="https://github.com/{esc(m["github_repo"])}" target="_blank" rel="noopener">Open GitHub Repo &rarr;</a>' if m.get("github_repo") else ""
        hf_btn_cls = "btn" if m.get("github_repo") else "btn btn-primary"
        hf_btn = f'<a class="{hf_btn_cls}" href="https://huggingface.co/{esc(m["huggingface_id"])}" target="_blank" rel="noopener">Hugging Face Weights &rarr;</a>' if m.get("huggingface_id") else ""
        lic_src_url = get_license_source_url(m)
        lic_checked = m.get("license_checked_at") or TODAY_ISO
        lic_src_btn = f'<a class="btn" href="{esc(lic_src_url)}" target="_blank" rel="noopener">Official LICENSE Source &nearr;</a>'
        gh_kpi_val = fmt_stars(gh) if gh.get("stars", 0) > 0 else (f"{hf['likes']:,} likes" if hf.get("likes", 0) > 0 else "Not verified yet")
        gh_kpi_lbl = "GitHub Stars" if gh.get("stars", 0) > 0 else "HF Community Likes"
        prov_badge = (
            '<span class="badge badge-warning">Auto-Audited from HF</span>'
            if m.get("auto_discovered")
            else '<span class="badge badge-neutral">Curated Spec</span>'
        )

        featured_guides = model_to_guides.get(m["slug"]) or []
        featured_in_html = ""
        if featured_guides:
            g_links = " &middot; ".join(
                f'<a href="../../guides/{esc(g["slug"])}/">{esc(g["title"])}</a>'
                for g in featured_guides
            )
            featured_in_html = f'<div class="featured-in-bar"><strong>Featured in:</strong> {g_links}</div>'

        # Render grouped family variants inside the canonical parent page
        variants = m.get("variants") or []
        variants_html = ""
        if variants:
            var_rows = []
            for v in variants:
                v_url = (
                    f"https://huggingface.co/{v['huggingface_id']}"
                    if v.get("huggingface_id")
                    else (f"https://github.com/{v['github_repo']}" if v.get("github_repo") else get_license_source_url(v))
                )
                v_vram = fmt_vram_pair(v)
                var_rows.append(
                    f"""
                    <tr>
                      <td><a href="{esc(v_url)}" target="_blank" rel="noopener"><strong>{esc(v['name'])}</strong> &nearr;</a><div style="font-size:12px;color:var(--muted);">{esc(v.get('huggingface_id') or v.get('github_repo') or 'Official checkpoint')}</div></td>
                      <td data-label="License Verdict">{render_license_verdict(v)}</td>
                      <td class="mono" data-label="Min / Rec VRAM">{esc(v_vram)}</td>
                      <td class="num" data-label="HF 30d">{esc(fmt_num(v.get('downloads_30d')))}</td>
                    </tr>
                    """
                )
            variants_html = f"""
            <h2>Model Family Variants &amp; Checkpoints ({len(variants)})</h2>
            <p style="font-size:13.5px;color:var(--muted);margin-top:0;">Near-duplicate checkpoints and version releases grouped under <strong>{esc(m['name'])}</strong> so the main index stays clean.</p>
            <div class="table-wrap">
              <table class="responsive-cards">
                <thead>
                  <tr><th>Variant</th><th>License Verdict</th><th>Min / Rec VRAM</th><th class="num">HF 30d</th></tr>
                </thead>
                <tbody>{"".join(var_rows)}</tbody>
              </table>
            </div>
            """

        body = f"""
        <h1>{esc(m['name'])}: License, VRAM &amp; Hardware Guide ({YEAR})</h1>
        <p class="lead">{esc(m['summary'])} {prov_badge}</p>
        {featured_in_html}

        <div class="grid grid-4">
          <div class="card"><div class="kpi-label">Commercial Status</div><div style="margin-top:6px;">{render_license_verdict(m, show_licenses=False)}</div><div class="kpi-sub">{esc(m['geo_restrictions'])}</div></div>
          <div class="card"><div class="kpi-label">Min / Rec VRAM</div><div class="kpi-value">{esc(fmt_vram_pair(m))}</div><div class="kpi-sub">{esc(fmt_mac_ram(m))}</div></div>
          <div class="card"><div class="kpi-label">{gh_kpi_lbl}</div><div class="kpi-value">{esc(gh_kpi_val)}</div><div class="kpi-sub">Momentum Score: {m['live_metrics']['momentum_score']}/100</div></div>
          <div class="card"><div class="kpi-label">HF 30d Downloads</div><div class="kpi-value">{esc(fmt_num(hf['downloads_30d']))}</div><div class="kpi-sub">Replaces: {esc(m['replaces_saas'])}</div></div>
        </div>

        <h2>Commercial &amp; Geographic License Audit</h2>
        <div class="card">
          <div class="grid grid-2">
            <div><strong>Code License:</strong> <span class="mono">{esc(m['code_license'])}</span></div>
            <div><strong>Model Weights License:</strong> {esc(m['weights_license'])}</div>
            <div><strong>Geographic / Revenue Rules:</strong> {esc(m['geo_restrictions'])}</div>
            <div><strong>Official Source:</strong> <a href="{esc(lic_src_url)}" target="_blank" rel="noopener">LICENSE / Model Card &nearr;</a> &middot; Checked: {esc(lic_checked)}</div>
          </div>
          <div class="quote-box"><strong>Audit Finding:</strong> {esc(m['license_notes'])}</div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;">{feat_pills}</div>
          <div class="btn-row">
            {gh_btn}
            {hf_btn}
            {lic_src_btn}
            <a class="btn" href="{esc(m['paper_url'])}" target="_blank" rel="noopener">Paper / Docs &rarr;</a>
          </div>
        </div>

        {variants_html}
        {build_quantization_vram_table(m)}
        {build_quickstart_block(m)}

        <h2>Can Your Computer Run {esc(m['name'])}?</h2>
        <div class="grid grid-3">{"".join(hw_cards)}</div>

        {render_cloud_affiliate_card(m['name'], m['cloud_gpu_tier'])}
        <div class="featured-in-bar" style="margin-top:14px;">
          <strong>Cloud API &amp; GPU Rental Cost:</strong>
          Compare <a href="../../api-pricing/{'video' if m['category'] == 'Video Generation' else 'voice'}/">live {'Video' if m['category'] == 'Video Generation' else 'Voice &amp; STT'} API rates</a>
          &middot; <a href="../../calculators/local-vs-api/">Local vs. Cloud API Break-Even Calculator &rarr;</a>
          &middot; <a href="../../licenses/commercial-safe-ai-audio-video/">Full License Audit</a>
        </div>
        {render_ad_slot("adsense_slot_inline")}
        {render_flag_error_bar(m['name'], f"/models/{m['slug']}/", bool(m.get("auto_discovered")))}

        <h2>Compare {esc(m['name'])} Head-to-Head</h2>
        <div class="pill-grid">{cmp_links}</div>
        """

        sw_ld = {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": m["name"],
            "applicationCategory": m["category"],
            "operatingSystem": "Linux, macOS, Windows",
            "description": m["summary"],
            "url": f"{SITE_URL}/models/{m['slug']}/",
            "codeRepository": repo_url,
            "license": lic_src_url,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        }

        html_doc = render_page(
            rel_path=f"/models/{m['slug']}/",
            title=f"{m['name']} ({YEAR}): Commercial License, VRAM Requirements & Alternatives",
            description=f"{m['name']} by {m['organization']}: {lbl} (checked {lic_checked}). VRAM: {fmt_vram_floor(m)}. Check official license source, hardware compatibility, and alternatives.",
            body_html=body,
            breadcrumbs=[
                ("Home", "/"),
                (m["category"], f"/category/{cat_slug}/"),
                (m["name"], f"/models/{m['slug']}/"),
            ],
            extra_json_ld=[sw_ld],
        )
        write_html(f"/models/{m['slug']}", html_doc, sitemap_urls, priority="0.9")


def generate_hardware_fit_pages(models: list[dict[str, Any]], sitemap_urls: list[tuple[str, str]]) -> None:
    """Generates all 108 dedicated 'Can [Device] run [Model]?' programmatic SEO pages."""
    for d in DEVICES:
        for m in models:
            fit_code = m["hardware_fit"][d["key"]]
            v_title, v_badge, v_box, v_desc = fit_info(fit_code)
            lic_lbl, lic_cls = license_badge(m["commercial_status"])

            # Find best alternatives in same category that run smoothly/tight on this exact device
            alts = [
                alt
                for alt in models
                if alt["slug"] != m["slug"]
                and alt["category"] == m["category"]
                and alt["hardware_fit"][d["key"]] in ("smooth", "tight")
            ]
            if not alts:
                alts = [
                    alt
                    for alt in models
                    if alt["slug"] != m["slug"] and alt["hardware_fit"][d["key"]] == "smooth"
                ][:4]

            alt_cards = "".join(
                f"""
                <div class="card">
                  <div style="display:flex;justify-content:space-between;gap:8px;align-items:start;">
                    <a href="../{alt['slug']}/"><strong>{esc(alt['name'])}</strong></a>
                    <span class="badge {fit_info(alt['hardware_fit'][d['key']])[1]}">{esc(fit_info(alt['hardware_fit'][d['key']])[0].replace('YES — ', ''))}</span>
                  </div>
                  <div style="font-size:12.5px;color:var(--muted);margin-top:6px;">{esc(alt['category'])} · {esc(fmt_vram_floor(alt))} · {esc(license_badge(alt['commercial_status'])[0])}</div>
                </div>
                """
                for alt in alts[:4]
            )

            other_hw = "".join(
                f'<a class="pill-link" href="../../{od["slug"]}/{m["slug"]}/">{esc(od["short"])}: {esc(fit_info(m["hardware_fit"][od["key"]])[0])}</a>'
                for od in DEVICES
                if od["slug"] != d["slug"]
            )

            spec_line = (
                "Not verified yet (no verified safetensors parameter count or VRAM spec yet)"
                if m.get("min_vram_gb") is None
                else f"{fmt_vram_floor(m)} · Recommended: {m['recommended_vram_gb']} GB VRAM · {fmt_mac_ram(m)}"
            )
            lic_checked = m.get("license_checked_at") or TODAY_ISO

            faq_items = [
                (
                    f"Can {d['name']} run {m['name']} locally?",
                    f"{v_title}. {m['name']} memory requirement: {spec_line}. {v_desc}",
                ),
                (
                    f"Is {m['name']} free for commercial use?",
                    f"{lic_lbl} (checked {lic_checked}). Code license is {m['code_license']} and model weights license is {m['weights_license']}. {m['license_notes']}",
                ),
                (
                    f"What cloud GPU should I use if my {d['short']} is too slow for {m['name']}?",
                    f"Recommended cloud tier: {m['cloud_gpu_tier']}. Using pay-per-minute cloud GPUs avoids buying expensive local hardware while running full precision.",
                ),
            ]
            faq_html = "".join(
                f'<div class="faq-item"><div class="faq-q">{esc(q)}</div><p class="faq-a">{esc(a)}</p></div>'
                for q, a in faq_items
            )
            faq_ld = {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": q,
                        "acceptedAnswer": {"@type": "Answer", "text": a},
                    }
                    for q, a in faq_items
                ],
            }

            body = f"""
            <h1>Can {esc(d['name'])} Run {esc(m['name'])}? ({YEAR} VRAM &amp; License Guide)</h1>
            <p class="lead">Hardware compatibility verdict, verified memory requirements, commercial licensing check, and local alternatives for running <strong>{esc(m['name'])}</strong> on a <strong>{esc(d['name'])}</strong>.</p>

            <div class="verdict-box {v_box}">
              <div>
                <div class="verdict-title">{esc(v_title)}</div>
                <div style="color:var(--muted);max-width:62ch;">{esc(v_desc)}</div>
              </div>
              <span class="badge {v_badge}">{esc(d['short'])} Verdict</span>
            </div>

            <div class="table-wrap">
              <table>
                <tbody>
                  <tr><th style="width:220px;">Your Hardware</th><td><strong>{esc(d['name'])}</strong> ({esc(d['spec'])})</td></tr>
                  <tr><th>{esc(m['name'])} Minimum Spec</th><td class="mono">{esc(spec_line)}</td></tr>
                  <tr><th>Commercial License</th><td>{render_license_verdict(m)}</td></tr>
                  <tr><th>Replaces Paid SaaS</th><td>{esc(m['replaces_saas'])}</td></tr>
                  <tr><th>Cloud GPU Fallback</th><td class="mono">{esc(m['cloud_gpu_tier'])}</td></tr>
                  <tr><th>Device Advice</th><td>{esc(d['upgrade_note'])}</td></tr>
                </tbody>
              </table>
            </div>

            <div class="btn-row">
              <a class="btn btn-primary" href="../../../models/{m['slug']}/">Full {esc(m['name'])} Dossier &rarr;</a>
              <a class="btn" href="../../../hardware/{d['slug']}/">All Models for {esc(d['short'])} &rarr;</a>
            </div>

            {render_cloud_affiliate_card(m['name'], m['cloud_gpu_tier']) if fit_code != 'smooth' else render_hardware_upgrade_card(d['key'])}
            {render_ad_slot("adsense_slot_inline")}

            <h2>Best Alternatives That Fit on {esc(d['short'])}</h2>
            <div class="grid grid-2">{alt_cards}</div>

            <h2>Check {esc(m['name'])} on Other Hardware</h2>
            <div class="pill-grid">{other_hw}</div>

            <h2>Frequently Asked Questions</h2>
            <div class="card">{faq_html}</div>
            {render_flag_error_bar(f"{d['short']} fit for {m['name']}", f"/can-it-run/{d['slug']}/{m['slug']}/", bool(m.get("auto_discovered")))}
            """

            html_doc = render_page(
                rel_path=f"/can-it-run/{d['slug']}/{m['slug']}/",
                title=f"Can {d['short']} Run {m['name']}? ({YEAR} VRAM & Speed Verdict)",
                description=f"{v_title}: Check if {d['name']} can run {m['name']} locally ({fmt_vram_floor(m)}), plus commercial license status (checked {lic_checked}) and alternatives.",
                body_html=body,
                breadcrumbs=[
                    ("Home", "/"),
                    ("Hardware Fit", "/hardware/"),
                    (d["short"], f"/hardware/{d['slug']}/"),
                    (f"{m['name']}?", f"/can-it-run/{d['slug']}/{m['slug']}/"),
                ],
                extra_json_ld=[faq_ld],
                noindex=not INDEX_LONG_TAIL,
            )
            write_html(
                f"/can-it-run/{d['slug']}/{m['slug']}",
                html_doc,
                sitemap_urls,
                priority="0.8",
                include_in_sitemap=INDEX_LONG_TAIL,
            )


def generate_hardware_hubs(models: list[dict[str, Any]], sitemap_urls: list[tuple[str, str]]) -> None:
    hub_cards = []
    for d in DEVICES:
        smooth = [m for m in models if m["hardware_fit"][d["key"]] == "smooth"]
        tight = [m for m in models if m["hardware_fit"][d["key"]] == "tight"]
        cloud = [m for m in models if m["hardware_fit"][d["key"]] == "cloud"]
        unknown = [m for m in models if m["hardware_fit"][d["key"]] == "unknown"]

        hub_cards.append(
            f"""
            <a class="card" href="{d['slug']}/" style="display:block;color:inherit;text-decoration:none;">
              <h3>{esc(d['name'])}</h3>
              <div style="font-size:13px;color:var(--muted);margin-bottom:10px;">{esc(d['spec'])}</div>
              <div style="display:flex;flex-wrap:wrap;gap:6px;">
                <span class="badge badge-success">{len(smooth)} Smooth</span>
                <span class="badge badge-warning">{len(tight)} Tight</span>
                <span class="badge badge-neutral">{len(cloud)} Cloud</span>
              </div>
            </a>
            """
        )

        rows = []
        ordered = smooth + tight + cloud + unknown
        for m in ordered:
            f_lbl, f_cls, _, _ = fit_info(m["hardware_fit"][d["key"]])
            rows.append(
                f"""
                <tr>
                  <td><a href="../../can-it-run/{d['slug']}/{m['slug']}/"><strong>{esc(m['name'])}</strong></a><div style="font-size:12px;color:var(--muted);">{esc(m['category'])}</div></td>
                  <td data-label="{esc(d['short'])} Fit"><span class="badge {f_cls}">{esc(f_lbl)}</span></td>
                  <td data-label="License Verdict">{render_license_verdict(m)}</td>
                  <td class="mono" data-label="Hardware">{esc(fmt_vram_floor(m))}</td>
                  <td class="num" data-label="GitHub Stars">{esc(fmt_stars(m['live_metrics']['github']))}</td>
                  <td data-label="Guide"><a href="../../can-it-run/{d['slug']}/{m['slug']}/">Full Fit Guide &rarr;</a></td>
                </tr>
                """
            )

        body = f"""
        <h1>Best Open Voice &amp; Video AI Models for {esc(d['name'])} ({YEAR})</h1>
        <p class="lead">{esc(d['spec'])}. {esc(d['upgrade_note'])}</p>

        <div class="grid grid-3" style="margin-bottom:20px;">
          <div class="card"><div class="kpi-label">Runs Smoothly</div><div class="kpi-value">{len(smooth)}</div><div class="kpi-sub">Best out-of-the-box local picks</div></div>
          <div class="card"><div class="kpi-label">Tight (Quantized)</div><div class="kpi-value">{len(tight)}</div><div class="kpi-sub">Works with FP8/Q4 or offload</div></div>
          <div class="card"><div class="kpi-label">Needs Cloud GPU</div><div class="kpi-value">{len(cloud)}</div><div class="kpi-sub">{len(unknown)} not verified yet</div></div>
        </div>
        <div class="featured-in-bar">
          <strong>Cloud API Alternative:</strong> Compare <a href="../../api-pricing/video/">Video API USD/min</a> &middot; <a href="../../api-pricing/voice/">Voice API USD/10 min</a> &middot; <a href="../../calculators/local-vs-api/">Local vs. Cloud Break-Even Calculator</a> &middot; <a href="../../hardware/rtx-3060-12gb/">RTX 3060 12GB Guide</a>
        </div>

        {render_hardware_upgrade_card(d['key'])}

        <div class="table-wrap">
          <table class="responsive-cards">
            <thead>
              <tr><th>Model</th><th>{esc(d['short'])} Fit</th><th>Commercial License</th><th>Min VRAM</th><th class="num">GitHub ★</th><th>Guide</th></tr>
            </thead>
            <tbody>{"".join(rows)}</tbody>
          </table>
        </div>
        {render_ad_slot("adsense_slot_inline")}
        """

        html_doc = render_page(
            rel_path=f"/hardware/{d['slug']}/",
            title=f"Best Voice & Video AI Models for {d['name']} ({YEAR})",
            description=f"{len(smooth)} smooth + {len(tight)} quantized open-source TTS, voice cloning, and video generation models verified for {d['name']}.",
            body_html=body,
            breadcrumbs=[("Home", "/"), ("Hardware Guides", "/hardware/"), (d["short"], f"/hardware/{d['slug']}/")],
        )
        write_html(f"/hardware/{d['slug']}", html_doc, sitemap_urls, priority="0.85")

    fits_12_smooth = sum(1 for m in models if m.get("min_vram_gb") is not None and m["min_vram_gb"] <= 8)
    fits_12_tight = sum(1 for m in models if m.get("min_vram_gb") is not None and 8 < m["min_vram_gb"] <= 12)
    hub_cards.append(
        f"""
        <a class="card" href="rtx-3060-12gb/" style="display:block;color:inherit;text-decoration:none;">
          <h3>RTX 3060 12GB</h3>
          <div style="font-size:13px;color:var(--muted);margin-bottom:10px;">NVIDIA 12 GB VRAM budget sweet spot (FP16 vs. quantized)</div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;">
            <span class="badge badge-success">{fits_12_smooth} Smooth</span>
            <span class="badge badge-warning">{fits_12_tight} Tight</span>
          </div>
        </a>
        """
    )

    # Hardware Index Page (/hardware/)
    idx_body = f"""
    <h1>Can My Machine Run Open Voice &amp; Video AI? ({YEAR} Hardware Hubs)</h1>
    <p class="lead">Select your laptop, Apple Silicon Mac, or NVIDIA GPU below to see every open-source TTS, voice cloning, speech-to-text, and video generation model tested for your exact memory tier.</p>
    <div class="grid grid-2">{"".join(hub_cards)}</div>
    """
    idx_html = render_page(
        rel_path="/hardware/",
        title=f"Can My Mac or GPU Run Voice & Video AI? ({YEAR} Hardware Matrix)",
        description="Browse open-source Voice and Video AI model compatibility by exact hardware: CPU laptops, MacBook 16GB, Mac Studio 32GB+, RTX 8GB, 16GB, and 24GB GPUs.",
        body_html=idx_body,
        breadcrumbs=[("Home", "/"), ("Hardware Guides", "/hardware/")],
    )
    write_html("/hardware", idx_html, sitemap_urls, priority="0.85")


def generate_comparison_pages(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    sitemap_urls: list[tuple[str, str]],
) -> None:
    all_links = []
    for a, b in pairs:
        slug = f"{a['slug']}-vs-{b['slug']}"
        all_links.append(f'<a class="pill-link" href="{slug}/">{esc(a["name"])} vs {esc(b["name"])}</a>')

        la_lbl, la_cls = license_badge(a["commercial_status"])
        lb_lbl, lb_cls = license_badge(b["commercial_status"])
        gha, hfa = a["live_metrics"]["github"], a["live_metrics"]["huggingface"]
        ghb, hfb = b["live_metrics"]["github"], b["live_metrics"]["huggingface"]

        # Deterministic plain-English quick verdict
        verdict_a = f"Pick <strong>{esc(a['name'])}</strong> if you want {esc(a['code_license'])}/{esc(a['weights_license'])} licensing, {esc(fmt_vram_floor(a))} VRAM, and {esc(a['languages_count'])}."
        verdict_b = f"Pick <strong>{esc(b['name'])}</strong> if you want {esc(b['code_license'])}/{esc(b['weights_license'])} licensing, {esc(fmt_vram_floor(b))} VRAM, and {esc(b['languages_count'])}."

        faq_items = [
            (
                f"Which is better for commercial use: {a['name']} or {b['name']}?",
                f"{a['name']} is rated '{la_lbl}' ({a['weights_license']}), while {b['name']} is rated '{lb_lbl}' ({b['weights_license']}). Always confirm geographic and revenue caps in the official LICENSE files before shipping commercial products.",
            ),
            (
                f"Which needs less GPU VRAM: {a['name']} or {b['name']}?",
                f"{a['name']} minimum VRAM: {fmt_vram_floor(a)} ({fmt_mac_ram(a)}), whereas {b['name']} minimum VRAM: {fmt_vram_floor(b)} ({fmt_mac_ram(b)}).",
            ),
        ]
        faq_ld = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": ans}}
                for q, ans in faq_items
            ],
        }

        body = f"""
        <h1>{esc(a['name'])} vs {esc(b['name'])} ({YEAR}): License, VRAM &amp; Feature Comparison</h1>
        <p class="lead">Head-to-head comparison of <strong>{esc(a['name'])}</strong> ({esc(a['organization'])}) vs <strong>{esc(b['name'])}</strong> ({esc(b['organization'])}) across commercial licensing, hardware requirements, and live open-source adoption.</p>

        <div class="grid grid-2" style="margin-bottom:20px;">
          <div class="card"><div class="kpi-label">When to choose {esc(a['name'])}</div><p style="margin:8px 0 0;">{verdict_a}</p></div>
          <div class="card"><div class="kpi-label">When to choose {esc(b['name'])}</div><p style="margin:8px 0 0;">{verdict_b}</p></div>
        </div>

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th style="width:210px;">Dimension</th>
                <th><a href="../../models/{a['slug']}/">{esc(a['name'])}</a></th>
                <th><a href="../../models/{b['slug']}/">{esc(b['name'])}</a></th>
              </tr>
            </thead>
            <tbody>
              <tr><th>Category</th><td>{esc(a['category'])}</td><td>{esc(b['category'])}</td></tr>
              <tr><th>Replaces Paid SaaS</th><td>{esc(a['replaces_saas'])}</td><td>{esc(b['replaces_saas'])}</td></tr>
              <tr><th>Commercial Verdict</th><td>{render_license_verdict(a, show_licenses=False)}</td><td>{render_license_verdict(b, show_licenses=False)}</td></tr>
              <tr><th>Code License</th><td class="mono">{esc(a['code_license'])}</td><td class="mono">{esc(b['code_license'])}</td></tr>
              <tr><th>Weights License</th><td>{esc(a['weights_license'])}</td><td>{esc(b['weights_license'])}</td></tr>
              <tr><th>Geo / Revenue Rules</th><td>{esc(a['geo_restrictions'])}</td><td>{esc(b['geo_restrictions'])}</td></tr>
              <tr><th>Min / Rec VRAM</th><td class="mono">{esc(fmt_vram_pair(a))}</td><td class="mono">{esc(fmt_vram_pair(b))}</td></tr>
              <tr><th>MacBook 16GB Fit</th><td><a href="../../can-it-run/macbook-16gb/{a['slug']}/">{esc(fit_info(a['hardware_fit']['mac16'])[0])}</a></td><td><a href="../../can-it-run/macbook-16gb/{b['slug']}/">{esc(fit_info(b['hardware_fit']['mac16'])[0])}</a></td></tr>
              <tr><th>RTX 4060 (8GB) Fit</th><td><a href="../../can-it-run/rtx-4060-8gb/{a['slug']}/">{esc(fit_info(a['hardware_fit']['rtx8'])[0])}</a></td><td><a href="../../can-it-run/rtx-4060-8gb/{b['slug']}/">{esc(fit_info(b['hardware_fit']['rtx8'])[0])}</a></td></tr>
              <tr><th>RTX 4080 (16GB) Fit</th><td><a href="../../can-it-run/rtx-4080-16gb/{a['slug']}/">{esc(fit_info(a['hardware_fit']['rtx16'])[0])}</a></td><td><a href="../../can-it-run/rtx-4080-16gb/{b['slug']}/">{esc(fit_info(b['hardware_fit']['rtx16'])[0])}</a></td></tr>
              <tr><th>ComfyUI Support</th><td>{'Yes' if a['supports_comfyui'] else 'No'}</td><td>{'Yes' if b['supports_comfyui'] else 'No'}</td></tr>
              <tr><th>Voice Cloning / Audio Sync</th><td>Cloning: {'Yes' if a['supports_cloning'] else 'No'} · Sync Audio: {'Yes' if a['supports_synced_audio'] else 'No'}</td><td>Cloning: {'Yes' if b['supports_cloning'] else 'No'} · Sync Audio: {'Yes' if b['supports_synced_audio'] else 'No'}</td></tr>
              <tr><th>GitHub Stars</th><td class="mono">{esc(fmt_stars(gha))}</td><td class="mono">{esc(fmt_stars(ghb))}</td></tr>
              <tr><th>Hugging Face 30d Downloads</th><td class="mono">{esc(fmt_num(hfa['downloads_30d']))}</td><td class="mono">{esc(fmt_num(hfb['downloads_30d']))}</td></tr>
              <tr><th>Momentum Score</th><td class="mono"><strong>{a['live_metrics']['momentum_score']}</strong> / 100</td><td class="mono"><strong>{b['live_metrics']['momentum_score']}</strong> / 100</td></tr>
            </tbody>
          </table>
        </div>

        {render_ad_slot("adsense_slot_inline")}

        <h2>Frequently Asked Questions</h2>
        <div class="card">
          {"".join(f'<div class="faq-item"><div class="faq-q">{esc(q)}</div><p class="faq-a">{esc(ans)}</p></div>' for q, ans in faq_items)}
        </div>
        {render_flag_error_bar(f"{a['name']} vs {b['name']}", f"/compare/{slug}/", bool(a.get("auto_discovered") or b.get("auto_discovered")))}
        """

        html_doc = render_page(
            rel_path=f"/compare/{slug}/",
            title=f"{a['name']} vs {b['name']} ({YEAR}): License, VRAM & Speed Compared",
            description=f"Compare {a['name']} ({la_lbl}, VRAM: {fmt_vram_floor(a)}) vs {b['name']} ({lb_lbl}, VRAM: {fmt_vram_floor(b)}) across commercial rules, Mac/RTX hardware fit, and live adoption.",
            body_html=body,
            breadcrumbs=[("Home", "/"), ("Comparisons", "/compare/"), (f"{a['name']} vs {b['name']}", f"/compare/{slug}/")],
            extra_json_ld=[faq_ld],
            noindex=not INDEX_LONG_TAIL,
        )
        write_html(
            f"/compare/{slug}",
            html_doc,
            sitemap_urls,
            priority="0.8",
            include_in_sitemap=INDEX_LONG_TAIL,
        )

    # Comparisons Directory (/compare/)
    idx_body = f"""
    <h1>All Open Voice &amp; Video AI Model Comparisons ({len(pairs)} Head-to-Head Guides)</h1>
    <p class="lead">Every meaningful pair across Video Generation, Text-to-Speech, Voice Cloning, and Speech-to-Text—auto-updated daily with live GitHub stars, Hugging Face downloads, and license checks.</p>
    <div class="pill-grid">{"".join(all_links)}</div>
    """
    idx_html = render_page(
        rel_path="/compare/",
        title=f"Open Voice & Video AI Comparisons ({YEAR}) — {len(pairs)} Head-to-Head Guides",
        description=f"Browse {len(pairs)} side-by-side comparisons of open-source voice and video AI models including Wan 2.2 vs LTX-Video and Kokoro vs Chatterbox.",
        body_html=idx_body,
        breadcrumbs=[("Home", "/"), ("Comparisons", "/compare/")],
        noindex=not INDEX_LONG_TAIL,
    )
    write_html(
        "/compare",
        idx_html,
        sitemap_urls,
        priority="0.85",
        include_in_sitemap=INDEX_LONG_TAIL,
    )


def generate_category_and_paper_pages(data: dict[str, Any], sitemap_urls: list[tuple[str, str]]) -> None:
    models = data["models"]
    for cat, slug in CATEGORY_SLUGS.items():
        subset = [m for m in models if m["category"] == cat]
        rows = []
        for m in subset:
            var_count = len(m.get("variants") or [])
            var_tag = f' <span class="badge badge-neutral" style="font-size:11px;padding:1px 6px;">+{var_count} variant{"s" if var_count != 1 else ""}</span>' if var_count else ""
            rows.append(
                f"""
                <tr>
                  <td><a href="../../models/{m['slug']}/"><strong>{esc(m['name'])}</strong></a>{var_tag}<div style="font-size:12px;color:var(--muted);">Replaces: {esc(m['replaces_saas'])}</div></td>
                  <td data-label="License Verdict">{render_license_verdict(m)}</td>
                  <td class="mono" data-label="Hardware">{esc(fmt_vram_floor(m))}</td>
                  <td class="num" data-label="HF 30d">{esc(fmt_num(m['live_metrics']['huggingface']['downloads_30d']))}</td>
                  <td class="num" data-label="GitHub Stars">{esc(fmt_stars(m['live_metrics']['github']))}</td>
                  <td class="num" data-label="Score"><strong>{m['live_metrics']['momentum_score']}</strong></td>
                </tr>
                """
            )
        cat_guides = [g for g in COMPARISON_GUIDES if cat in g["categories"]]
        cat_guide_html = ""
        if cat_guides:
            g_links = " &middot; ".join(
                f'<a href="../../guides/{esc(g["slug"])}/">{esc(g["title"])} &rarr;</a>'
                for g in cat_guides
            )
            cat_guide_html = f'<div class="featured-in-bar"><strong>Comparison Guide:</strong> {g_links}</div>'
        body = f"""
        <h1>Best Open-Source {esc(cat)} Models ({YEAR})</h1>
        <p class="lead">Live ranked index of open {esc(cat.lower())} model families verified for commercial safety, geographic restrictions, and local VRAM floors.</p>
        {cat_guide_html}
        <div class="table-wrap">
          <table class="responsive-cards">
            <thead><tr><th>Model</th><th>Commercial License</th><th>Min VRAM</th><th class="num">HF 30d</th><th class="num">GitHub ★</th><th class="num">Score</th></tr></thead>
            <tbody>{"".join(rows)}</tbody>
          </table>
        </div>
        """
        html_doc = render_page(
            rel_path=f"/category/{slug}/",
            title=f"Best Open-Source {cat} Models ({YEAR}) — License & VRAM Ranked",
            description=f"Compare {len(subset)} leading open-source {cat} models ranked by GitHub stars, Hugging Face downloads, commercial licensing, and local GPU requirements.",
            body_html=body,
            breadcrumbs=[("Home", "/"), (cat, f"/category/{slug}/")],
        )
        write_html(f"/category/{slug}", html_doc, sitemap_urls, priority="0.85")


def _safe_guide_rank_key(m: dict[str, Any]) -> tuple[Any, ...]:
    """Documented deterministic ranking rule for commercial-safe picks:
    1. Verified hardware floor first (min_vram_gb is not None)
    2. Higher 30-day Hugging Face downloads
    3. Higher GitHub stars (tie-breaker when HF downloads are 0)
    4. Lower verified minimum VRAM floor, then lower recommended VRAM
    5. Stable slug order
    """
    vram = m.get("min_vram_gb")
    rec = m.get("recommended_vram_gb")
    hf_dl = m["live_metrics"]["huggingface"]["downloads_30d"]
    gh_st = m["live_metrics"]["github"]["stars"]
    return (
        0 if vram is not None else 1,
        -hf_dl,
        -gh_st,
        vram if vram is not None else 9999,
        rec if rec is not None else 9999,
        m["slug"],
    )


def _popularity_rank_key(m: dict[str, Any]) -> tuple[Any, ...]:
    return (
        -m["live_metrics"]["huggingface"]["downloads_30d"],
        -m["live_metrics"]["github"]["stars"],
        m["slug"],
    )


def derive_honest_con(m: dict[str, Any]) -> str:
    """Derives one factual, data-backed con strictly from fields already on the model page."""
    st = m.get("commercial_status")
    geo = (m.get("geo_restrictions") or "").strip()
    weights = m.get("weights_license") or "Not verified yet"
    min_v = m.get("min_vram_gb")
    rec_v = m.get("recommended_vram_gb")
    mac_r = m.get("mac_ram_gb")
    hf_dl = m["live_metrics"]["huggingface"]["downloads_30d"]
    gh_st = m["live_metrics"]["github"]["stars"]

    if st in ("split_non_commercial", "archived_non_commercial"):
        return f"Not commercial-safe: model weights carry {weights} ({geo or 'non-commercial terms'})."
    if st == "geo_or_revenue_cap":
        return f"Commercial use is restricted ({geo or weights}) — verify terms before shipping commercially."
    if st == "needs_review":
        return f"Flagged Needs Review ({geo or 'ambiguous or custom license terms'}) — excluded from commercial-safe picks."
    if min_v is None:
        return "Local hardware requirements (VRAM and Mac RAM) are not verified yet in automated metadata."
    if min_v >= 16:
        rec_str = f"{rec_v} GB recommended" if rec_v is not None else "high VRAM recommended"
        mac_str = f"; {mac_r} GB+ Mac RAM" if mac_r is not None else ""
        return f"High local hardware floor ({min_v} GB min / {rec_str}{mac_str}) — most laptops and 8–12 GB GPUs need cloud compute."
    if min_v >= 10:
        rec_str = f" / {rec_v} GB rec" if rec_v is not None else ""
        mac_str = f" or {mac_r} GB+ Mac RAM" if mac_r is not None else ""
        return f"Requires at least {min_v} GB VRAM ({min_v} GB min{rec_str}{mac_str}), ruling out 8 GB GPUs and CPU-only laptops."
    if min_v >= 6:
        rec_str = f" / {rec_v} GB rec" if rec_v is not None else ""
        mac_str = f" or {mac_r} GB+ Mac RAM" if mac_r is not None else ""
        return f"Needs a dedicated GPU ({min_v} GB min{rec_str}{mac_str}); not practical on CPU-only laptops."
    if min_v >= 4:
        rec_str = f" / {rec_v} GB rec" if rec_v is not None else ""
        mac_str = f" or {mac_r} GB+ Mac RAM" if mac_r is not None else ""
        return f"Requires {min_v} GB min{rec_str} VRAM{mac_str}; CPU-only laptops need cloud compute or a lighter runtime."
    if m.get("category") == "Text-to-Speech" and not m.get("supports_cloning"):
        rec_str = f"{rec_v} GB VRAM" if rec_v is not None else "a GPU"
        return f"Text-to-speech only (Zero-Shot Voice Cloning: No on model spec); {rec_str} recommended for faster generation."
    if hf_dl == 0:
        return "30-day Hugging Face download count is not verified yet for this entry (tracked primarily via GitHub)."
    if gh_st == 0:
        return "No verified first-party GitHub star count linked (tracked primarily via Hugging Face)."
    return f"Recommended hardware is {rec_v} GB VRAM ({mac_r} GB+ Mac RAM) for full-precision throughput."


def derive_trap_reason(m: dict[str, Any]) -> tuple[str, str]:
    """Returns (short_category_reason, detail_reason) strictly from model metadata."""
    st = m.get("commercial_status")
    geo = (m.get("geo_restrictions") or "").strip()
    weights = m.get("weights_license") or "Not verified yet"
    notes_low = (m.get("license_notes") or "").lower()
    geo_low = geo.lower()

    if st in ("split_non_commercial", "archived_non_commercial"):
        detail = f"Weights use {weights}" + (f" ({geo})" if geo and geo_low != "none" else "")
        return "Non-commercial weights", detail
    if st == "geo_or_revenue_cap":
        reasons: list[str] = []
        if any(k in geo_low or k in notes_low for k in ("eu", "uk", "south korea", "excludes", "territory")):
            reasons.append("Geo restriction")
        if any(k in geo_low or k in notes_low for k in ("arr", "revenue", "mau", "$10m", "cap")):
            reasons.append("Revenue / MAU cap")
        if "registration" in geo_low or "registration" in notes_low:
            reasons.append("Commercial registration required")
        tag = " + ".join(reasons) if reasons else "Conditional commercial license"
        detail = geo if geo and geo_low != "none" else weights
        return tag, detail
    return "Needs Review", (geo if geo and geo_low != "none" else f"Unverified or mixed terms ({weights})")


def select_guide_data(guide: dict[str, Any], models: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically derives quick picks, featured cards, license traps, and true last-verified date."""
    eligible = [m for m in models if m["category"] in guide["categories"]]
    safe_models = sorted(
        [m for m in eligible if m.get("commercial_status") == "commercial_safe"],
        key=_safe_guide_rank_key,
    )
    non_safe_models = sorted(
        [m for m in eligible if m.get("commercial_status") != "commercial_safe"],
        key=_popularity_rank_key,
    )

    # True pipeline verification date across the guide's underlying models (NEVER auto-bumped to TODAY_ISO)
    checked_dates = sorted(
        {m.get("license_checked_at") for m in eligible if m.get("license_checked_at") and re.match(r"^\d{4}-\d{2}-\d{2}$", str(m.get("license_checked_at")))}
    )
    last_verified_date = checked_dates[-1] if checked_dates else "Not verified yet"

    quick_picks: list[dict[str, Any]] = []
    used_safe_slugs: set[str] = set()

    # 1. Best commercial-safe all-rounder (rank #1 commercial-safe)
    all_rounder = safe_models[0] if safe_models else None

    # 2. Best for low hardware / CPU (strictly commercial-safe, verified min_vram <= low_hw_max_vram)
    low_hw_max = int(guide.get("low_hw_max_vram", 8))
    low_hw_pool = [
        m
        for m in safe_models
        if m.get("min_vram_gb") is not None and m["min_vram_gb"] <= low_hw_max
    ]
    low_hw_pool.sort(
        key=lambda m: (
            m["min_vram_gb"],
            m["recommended_vram_gb"] if m.get("recommended_vram_gb") is not None else 9999,
            -m["live_metrics"]["huggingface"]["downloads_30d"],
            -m["live_metrics"]["github"]["stars"],
            m["slug"],
        )
    )
    low_hw_pick = low_hw_pool[0] if low_hw_pool else None

    if all_rounder:
        if low_hw_pick and low_hw_pick["slug"] == all_rounder["slug"]:
            quick_picks.append(
                {
                    "kind": "commercial_safe",
                    "label": "Best commercial-safe all-rounder & low-hardware / CPU pick",
                    "model": all_rounder,
                    "rule": "Rank #1 Commercial-Safe by verified hardware + 30d HF downloads, and lowest verified VRAM floor",
                }
            )
            used_safe_slugs.add(all_rounder["slug"])
        else:
            quick_picks.append(
                {
                    "kind": "commercial_safe",
                    "label": "Best commercial-safe all-rounder",
                    "model": all_rounder,
                    "rule": "Rank #1 Commercial-Safe by verified hardware + 30d HF downloads",
                }
            )
            used_safe_slugs.add(all_rounder["slug"])
            if low_hw_pick:
                quick_picks.append(
                    {
                        "kind": "commercial_safe",
                        "label": "Best commercial-safe for low hardware / CPU",
                        "model": low_hw_pick,
                        "rule": f"Lowest verified VRAM floor (<= {low_hw_max} GB) among Commercial-Safe models",
                    }
                )
                used_safe_slugs.add(low_hw_pick["slug"])

    # If NO commercial-safe model fits <= low_hw_max_vram (e.g. Video Generation), add an honest non-pick callout
    if not low_hw_pick:
        lowest_note = (
            f"{all_rounder['name']} ({fmt_vram_pair(all_rounder)}) is currently the lowest-VRAM Commercial-Safe option; smaller GPUs and laptops need cloud compute."
            if all_rounder
            else "No Commercial-Safe models currently exist in this category."
        )
        quick_picks.append(
            {
                "kind": "note",
                "label": f"Low hardware / CPU (<= {low_hw_max} GB VRAM)",
                "model": None,
                "note_text": f"No Commercial-Safe model currently fits <= {low_hw_max} GB VRAM. {lowest_note}",
                "rule": "Rule check: 0 Commercial-Safe models with verified min_vram_gb <= 8",
            }
        )

    # 3. Best for the guide's main job (distinct commercial-safe model matching main_job_category / streaming)
    main_job_cat = guide["main_job_category"]
    main_job_candidates = [
        m for m in safe_models if m["category"] == main_job_cat and m["slug"] not in used_safe_slugs
    ]
    if guide.get("main_job_prefer_streaming"):
        streaming_cands = [m for m in main_job_candidates if m.get("supports_streaming")]
        if streaming_cands:
            main_job_candidates = streaming_cands
    if main_job_candidates:
        mj_pick = main_job_candidates[0]
        quick_picks.append(
            {
                "kind": "commercial_safe",
                "label": guide["main_job_label"],
                "model": mj_pick,
                "rule": f"Top distinct Commercial-Safe model in {main_job_cat} by documented ranking rule",
            }
        )
        used_safe_slugs.add(mj_pick["slug"])

    # 4. If fewer than 3 commercial-safe quick picks and another verified distinct commercial-safe model exists, add runner-up
    safe_pick_count = sum(1 for qp in quick_picks if qp["kind"] == "commercial_safe")
    if safe_pick_count < 3:
        runner_ups = [
            m for m in safe_models if m["slug"] not in used_safe_slugs and m.get("min_vram_gb") is not None
        ]
        if runner_ups:
            ru = runner_ups[0]
            quick_picks.append(
                {
                    "kind": "commercial_safe",
                    "label": "Commercial-safe runner-up",
                    "model": ru,
                    "rule": "Next highest-ranked distinct Commercial-Safe model with verified hardware",
                }
            )
            used_safe_slugs.add(ru["slug"])

    # 5. "Popular, but a license trap" warning pick (prefer NC traps; if a geo/rev cap dominates downloads in Video, flag the top non-safe model)
    nc_traps = [
        m for m in non_safe_models if m.get("commercial_status") in ("split_non_commercial", "archived_non_commercial")
    ]
    trap_pick: dict[str, Any] | None = None
    if guide["slug"] == "commercial-safe-local-video-models" and non_safe_models:
        trap_pick = non_safe_models[0]
    elif nc_traps:
        trap_pick = nc_traps[0]
    elif non_safe_models:
        trap_pick = non_safe_models[0]

    if trap_pick:
        reason_tag, reason_detail = derive_trap_reason(trap_pick)
        quick_picks.append(
            {
                "kind": "trap",
                "label": "Popular, but a license trap / restricted",
                "model": trap_pick,
                "trap_reason": f"{reason_tag}: {reason_detail}",
                "rule": "Highest-download non-Commercial-Safe model in category",
            }
        )

    # Build featured model cards (5-8 models): quick-pick commercial-safe models first, then top safe models up to max_safe_featured,
    # then top non-safe models up to max_featured so readers can verify traps side-by-side.
    featured_models: list[dict[str, Any]] = []
    seen_feat: set[str] = set()

    for qp in quick_picks:
        if qp["kind"] == "commercial_safe" and qp["model"] and qp["model"]["slug"] not in seen_feat:
            featured_models.append(qp["model"])
            seen_feat.add(qp["model"]["slug"])

    max_safe = int(guide.get("max_safe_featured", 5))
    for m in safe_models:
        if len(featured_models) >= max_safe:
            break
        if m["slug"] not in seen_feat:
            featured_models.append(m)
            seen_feat.add(m["slug"])

    max_feat = int(guide.get("max_featured", 7))
    if trap_pick and trap_pick["slug"] not in seen_feat and len(featured_models) < max_feat:
        featured_models.append(trap_pick)
        seen_feat.add(trap_pick["slug"])

    for m in non_safe_models:
        if len(featured_models) >= max_feat:
            break
        if m["slug"] not in seen_feat:
            featured_models.append(m)
            seen_feat.add(m["slug"])

    # Backfill with any remaining safe models if still under max_feat
    for m in safe_models:
        if len(featured_models) >= max_feat:
            break
        if m["slug"] not in seen_feat:
            featured_models.append(m)
            seen_feat.add(m["slug"])

    return {
        "guide": guide,
        "eligible_models": eligible,
        "safe_models": safe_models,
        "non_safe_models": non_safe_models,
        "quick_picks": quick_picks,
        "featured_models": featured_models,
        "last_verified_date": last_verified_date,
    }


def generate_comparison_guides(
    guide_plans: list[dict[str, Any]],
    sitemap_urls: list[tuple[str, str]],
) -> None:
    """Generates the 3 indexable rule-based comparison guides under /guides/<slug>/."""
    aff = MONETIZATION.get("affiliates") or {}
    cg = aff.get("cloud_gpu") or {}
    vast_name = (cg.get("primary_name") or "Vast.ai Spot GPUs").strip()
    vast_url = (cg.get("primary_url") or "https://vast.ai/").strip()
    aff_enabled = bool(aff.get("enabled", True)) and bool(vast_url)
    aff_disc = aff.get(
        "disclosure_short",
        "Disclosure: Cloud GPU referral links may earn a commission at no extra cost to you. Sponsor placements never change model rankings or license verdicts.",
    )

    for plan in guide_plans:
        g = plan["guide"]
        quick_picks = plan["quick_picks"]
        featured_models = plan["featured_models"]
        non_safe_models = plan["non_safe_models"]
        last_verified = plan["last_verified_date"]
        safe_count = len(plan["safe_models"])
        total_cat = len(plan["eligible_models"])

        # 1. Quick Picks list (3-4 one-line picks + trap warning)
        qp_items: list[str] = []
        for qp in quick_picks:
            m = qp["model"]
            if qp["kind"] == "commercial_safe" and m:
                dl_txt = fmt_num(m["live_metrics"]["huggingface"]["downloads_30d"])
                dl_part = f"{dl_txt} 30d HF downloads" if m["live_metrics"]["huggingface"]["downloads_30d"] > 0 else f"{fmt_stars(m['live_metrics']['github'])} GitHub stars"
                qp_items.append(
                    f'<li class="guide-pick-item" data-commercial-safe-pick="true" data-pick-slug="{esc(m["slug"])}">'
                    f'<span class="badge badge-success">Commercial-Safe Pick</span> '
                    f'<strong>{esc(qp["label"])}:</strong> '
                    f'<a href="../../models/{esc(m["slug"])}/"><strong>{esc(m["name"])}</strong></a> '
                    f'&mdash; <span class="mono">{esc(m["code_license"])}</span> code &amp; weights, '
                    f'{esc(fmt_vram_pair(m))} VRAM, {esc(fmt_mac_ram(m))}, {esc(dl_part)}.'
                    f"</li>"
                )
            elif qp["kind"] == "trap" and m:
                lbl, cls = license_badge(m["commercial_status"])
                qp_items.append(
                    f'<li class="guide-pick-item guide-pick-trap" data-pick-kind="trap" data-pick-slug="{esc(m["slug"])}">'
                    f'<span class="badge {cls}">{esc(lbl)}</span> '
                    f'<strong>{esc(qp["label"])}:</strong> '
                    f'<a href="../../models/{esc(m["slug"])}/"><strong>{esc(m["name"])}</strong></a> '
                    f'&mdash; {esc(qp["trap_reason"])}.'
                    f"</li>"
                )
            else:
                qp_items.append(
                    f'<li class="guide-pick-item" data-pick-kind="note">'
                    f'<span class="badge badge-neutral">Hardware Reality</span> '
                    f'<strong>{esc(qp["label"])}:</strong> {esc(qp["note_text"])}'
                    f"</li>"
                )

        # 2. Featured Model Cards (5-8 cards, identical fields every time)
        cards_html: list[str] = []
        for idx, m in enumerate(featured_models, 1):
            lbl, cls = license_badge(m["commercial_status"])
            lic_src = get_license_source_url(m)
            lic_chk = m.get("license_checked_at") or "Not verified yet"
            code_lic = m.get("code_license") or "Not verified yet"
            weights_lic = m.get("weights_license") or "Not verified yet"
            vram_txt = fmt_vram_pair(m)
            mac_txt = fmt_mac_ram(m)
            hf_txt = fmt_num(m["live_metrics"]["huggingface"]["downloads_30d"])
            gh_txt = fmt_stars(m["live_metrics"]["github"])
            con_txt = derive_honest_con(m)

            # Vast.ai referral link ONLY when verified hardware floor genuinely requires cloud GPU for most users (>= 12 GB min VRAM)
            needs_cloud = m.get("min_vram_gb") is not None and m["min_vram_gb"] >= 12
            cloud_html = ""
            if aff_enabled and needs_cloud:
                tier = m.get("cloud_gpu_tier") or "Pay-per-minute Cloud GPU"
                cloud_html = (
                    f'<div class="guide-cloud-box">'
                    f'<div><strong>Need a Cloud GPU?</strong> <span class="mono">{esc(tier)}</span> '
                    f'&middot; <a href="{esc(vast_url)}" target="_blank" rel="sponsored noopener">Rent on {esc(vast_name)} &rarr;</a></div>'
                    f'<div class="lic-meta">{esc(aff_disc)}</div>'
                    f"</div>"
                )

            cards_html.append(
                f"""
                <article class="card guide-model-card" data-guide-model-slug="{esc(m['slug'])}" data-comm="{esc(m['commercial_status'])}">
                  <div class="guide-card-head">
                    <div>
                      <span class="kpi-label">#{idx} &middot; {esc(m['category'])}</span>
                      <h3 style="margin:4px 0 0;font-size:1.1rem;"><a href="../../models/{esc(m['slug'])}/">{esc(m['name'])}</a></h3>
                    </div>
                    <span class="badge {cls}">{esc(lbl)}</span>
                  </div>
                  <dl class="guide-spec-grid">
                    <div>
                      <dt>Code License</dt>
                      <dd class="mono">{esc(code_lic)}</dd>
                    </div>
                    <div>
                      <dt>Weights License</dt>
                      <dd>{esc(weights_lic)}</dd>
                    </div>
                    <div>
                      <dt>License Source &amp; Audit Date</dt>
                      <dd><a href="{esc(lic_src)}" target="_blank" rel="noopener">Official LICENSE &nearr;</a> &middot; Checked: {esc(lic_chk)}</dd>
                    </div>
                    <div>
                      <dt>Hardware Floor (VRAM / Mac RAM)</dt>
                      <dd class="mono">{esc(vram_txt)} &middot; {esc(mac_txt)}</dd>
                    </div>
                    <div>
                      <dt>30-Day HF Downloads</dt>
                      <dd class="mono">{esc(hf_txt)}</dd>
                    </div>
                    <div>
                      <dt>GitHub Stars</dt>
                      <dd class="mono">{esc(gh_txt)}</dd>
                    </div>
                  </dl>
                  <div class="guide-con-box"><strong>Honest Con:</strong> {esc(con_txt)}</div>
                  {cloud_html}
                  <div class="btn-row" style="margin-top:12px;">
                    <a class="btn btn-primary" href="../../models/{esc(m['slug'])}/">Full Model Dossier &amp; Hardware Fit &rarr;</a>
                    <a class="btn" href="{esc(lic_src)}" target="_blank" rel="noopener">Official LICENSE &nearr;</a>
                  </div>
                </article>
                """
            )

        # 3. License Traps section (every non-commercial-safe model in the guide's categories)
        trap_rows: list[str] = []
        for m in non_safe_models:
            lbl, cls = license_badge(m["commercial_status"])
            reason_tag, reason_detail = derive_trap_reason(m)
            lic_src = get_license_source_url(m)
            lic_chk = m.get("license_checked_at") or "Not verified yet"
            code_lic = m.get("code_license") or "Not verified yet"
            weights_lic = m.get("weights_license") or "Not verified yet"
            trap_rows.append(
                f"""
                <tr>
                  <td><a href="../../models/{esc(m['slug'])}/"><strong>{esc(m['name'])}</strong></a><div style="font-size:12px;color:var(--muted);">{esc(m['category'])}</div></td>
                  <td data-label="Verdict"><span class="badge {cls}">{esc(lbl)}</span></td>
                  <td data-label="Why Not Commercial-Safe"><strong>{esc(reason_tag)}:</strong> {esc(reason_detail)}<div class="lic-meta">Code: {esc(code_lic)} &middot; Weights: {esc(weights_lic)}</div></td>
                  <td data-label="Source"><a href="{esc(lic_src)}" target="_blank" rel="noopener">Official LICENSE &nearr;</a><div class="lic-meta">Checked: {esc(lic_chk)}</div></td>
                </tr>
                """
            )

        traps_html = (
            f"""
            <section id="license-traps" style="margin-top:28px;">
              <h2>License Traps &amp; Restricted Models to Avoid Selling With ({len(non_safe_models)})</h2>
              <p style="font-size:14px;color:var(--muted);margin-top:0;">These models appear in {" / ".join(esc(c) for c in g["categories"])} and are often popular on Hugging Face or GitHub, but are <strong>not</strong> labeled Commercial-Safe due to non-commercial weights, geographic exclusions, revenue/MAU caps, or unverified terms.</p>
              <div class="table-wrap">
                <table class="responsive-cards">
                  <thead>
                    <tr><th>Model</th><th>Verdict</th><th>Why Not Commercial-Safe</th><th>Official Source</th></tr>
                  </thead>
                  <tbody>{"".join(trap_rows)}</tbody>
                </table>
              </div>
            </section>
            """
            if trap_rows
            else '<section id="license-traps"><h2>License Traps</h2><p style="color:var(--muted);">No non-commercial or restricted models are currently listed in this category.</p></section>'
        )

        # Related categories links
        cat_links_html = " &middot; ".join(
            f'<a href="../../category/{esc(CATEGORY_SLUGS[c])}/">Browse all {esc(c)} models &rarr;</a>'
            for c in g["categories"]
            if c in CATEGORY_SLUGS
        )

        body = f"""
        <section style="padding:18px 0 6px;">
          <h1>{esc(g['title'])}</h1>
          <p class="lead" data-license-verified-date="{esc(last_verified)}">
            <strong>How picks were chosen:</strong> {esc(GUIDE_RANKING_RULE_DESC)}
            Currently <strong>{safe_count} of {total_cat}</strong> model families in {" / ".join(esc(c) for c in g['categories'])} are verified Commercial-Safe.
            <strong>Licenses last verified in pipeline: {esc(last_verified)}</strong>.
          </p>
          <p class="disclosure-note" style="margin-top:0;">{esc(EDITORIAL_DISCLOSURE)}</p>
          <div class="featured-in-bar" style="margin-top:10px;">
            <strong>Compare Cloud API Costs:</strong>
            <a href="../../api-pricing/{'video' if 'Video Generation' in g['categories'] else 'voice'}/">{'Video API USD/min' if 'Video Generation' in g['categories'] else 'Voice &amp; STT API USD/10 min'}</a>
            &middot; <a href="../../calculators/local-vs-api/">Local vs. Cloud Break-Even Calculator</a>
            &middot; <a href="../../deprecations/">API Deprecation Tracker</a>
          </div>
        </section>

        <section class="card guide-quick-picks" aria-label="Quick Picks">
          <div class="kpi-label">Quick Picks (Rule-Derived From Live Pipeline Data)</div>
          <ul class="guide-pick-list">{"".join(qp_items)}</ul>
        </section>

        {render_newsletter_section(root_prefix="../../")}

        <section id="featured-models">
          <h2>Featured Models Compared ({len(featured_models)})</h2>
          <p style="font-size:14px;color:var(--muted);margin-top:0;">Every card uses identical fields directly from our daily model dossiers. Missing hardware or download figures are labeled <em>Not verified yet</em> instead of guessed. {cat_links_html}</p>
          <div class="guide-card-list">{"".join(cards_html)}</div>
        </section>

        {traps_html}
        """

        item_list_ld = {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": g["title"],
            "description": g["description"],
            "url": f"{SITE_URL}/guides/{g['slug']}/",
            "numberOfItems": len(featured_models),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": idx,
                    "name": m["name"],
                    "url": f"{SITE_URL}/models/{m['slug']}/",
                }
                for idx, m in enumerate(featured_models, 1)
            ],
        }

        html_doc = render_page(
            rel_path=f"/guides/{g['slug']}/",
            title=g["title"],
            description=g["description"],
            body_html=body,
            breadcrumbs=[
                ("Home", "/"),
                (g["short_title"], f"/guides/{g['slug']}/"),
            ],
            extra_json_ld=[item_list_ld],
            noindex=False,
            footer_checked_date=last_verified,
        )
        write_html(f"/guides/{g['slug']}", html_doc, sitemap_urls, priority="0.9", include_in_sitemap=True)


def generate_papers_page(data: dict[str, Any], sitemap_urls: list[tuple[str, str]]) -> None:
    # Daily arXiv Paper Scout Page (/papers/)
    paper_cards = "".join(
        f"""
        <article class="card">
          <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:8px;font-size:12px;">
            <span class="badge badge-neutral">{esc(p['detected_category'])}</span>
            <span class="mono" style="color:var(--muted);">{esc(p['published_date'])}</span>
          </div>
          <h3>{esc(p['title'])}</h3>
          <div style="font-size:12.5px;color:var(--muted);margin-bottom:8px;">{esc(p['authors'])}</div>
          <p style="font-size:13.5px;color:var(--muted);margin:0 0 12px;">{esc(p['abstract_snippet'])}</p>
          <a href="{esc(p['paper_url'])}" target="_blank" rel="noopener">Read arXiv Paper &rarr;</a>
        </article>
        """
        for p in data.get("papers", [])
    )
    p_body = f"""
    <h1>Daily Open Voice &amp; Video AI Research Scout</h1>
    <p class="lead">Automatically collected from arXiv (cs.SD, eess.AS, cs.CV) by Agent 1 every morning at 06:00 UTC.</p>
    <div class="grid grid-2">{paper_cards}</div>
    """
    p_html = render_page(
        rel_path="/papers/",
        title=f"Daily Open Voice & Video AI Papers ({YEAR}) — arXiv Scout",
        description="Fresh daily arXiv preprints in open-source text-to-speech, voice cloning, speech recognition, and video generation.",
        body_html=p_body,
        breadcrumbs=[("Home", "/"), ("Daily Papers", "/papers/")],
    )
    write_html("/papers", p_html, sitemap_urls, priority="0.75")


def generate_trust_and_monetization_pages(data: dict[str, Any], sitemap_urls: list[tuple[str, str]]) -> None:
    """Generates /sponsor/ (B2B GPU/API sponsor inquiry), /about/, /privacy/, and /contact/."""
    sp = MONETIZATION.get("sponsorship") or {}
    headline = sp.get("headline", "Sponsor a Category, Hardware Hub, or Model Index")
    summary = sp.get(
        "summary",
        "Reach open-source AI creators and developers at the exact moment they check VRAM floors, commercial licenses, and cloud GPU options.",
    )
    subject = urllib.parse.quote(sp.get("contact_subject", "Sponsorship Inquiry — Open Voice & Video AI Radar"))
    mailto_sponsor = f"mailto:{CONTACT_EMAIL}?subject={subject}"
    stats = data["stats"]

    # 1. /sponsor/ — Direct B2B Sponsor Slot for Cloud GPU / Serverless Inference Providers
    sponsor_body = f"""
    <h1>{esc(headline)}</h1>
    <p class="lead">{esc(summary)}</p>

    <div class="quote-box"><strong>Editorial Independence Policy:</strong> {esc(EDITORIAL_DISCLOSURE)}</div>

    <div class="grid grid-2" style="margin-top:20px;">
      <div class="card" style="border-color:var(--primary);">
        <div class="kpi-label" style="color:var(--primary);">GPU Cloud &amp; Inference API Sponsors</div>
        <h2 style="margin:8px 0 10px;">Clearly Labeled Native Placements</h2>
        <p style="color:var(--muted);">Place a clearly labeled cloud-run option on &ldquo;Tight / Needs Cloud GPU&rdquo; compatibility guides or category hubs. We publish zero unverified traffic promises—live Cloudflare Web Analytics can be shared on request.</p>
        <ul style="padding-left:18px;color:var(--muted);line-height:1.8;">
          <li>Category-wide sponsorship (e.g., Video Generation or Voice Cloning)</li>
          <li>Hardware Hub placement (e.g., RTX 8 GB / MacBook 16 GB guides)</li>
          <li>Daily automated index covering {stats['total_models']} canonical model families ({stats.get('total_audited_entries', stats['total_models'])} checkpoints audited)</li>
          <li>Strictly open-source media &amp; developer infrastructure partners only</li>
          <li>Zero influence over model rankings, momentum scores, or license verdicts</li>
        </ul>
        <div class="btn-row">
          <a class="btn btn-primary" href="{esc(mailto_sponsor)}">Inquire About Sponsorship &rarr;</a>
        </div>
      </div>

      <div class="card">
        <div class="kpi-label">Open Dataset &amp; Community Corrections</div>
        <h2 style="margin:8px 0 10px;">Free Daily Updates via GitHub</h2>
        <p style="color:var(--muted);">Every model dossier, daily historical snapshot, and license audit is refreshed automatically at 06:00 UTC. Watch the repository for daily diffs or flag a license/VRAM correction directly.</p>
        <ul style="padding-left:18px;color:var(--muted);line-height:1.8;">
          <li>Append-only daily snapshots &amp; license-change event log</li>
          <li>1-click &ldquo;Flag an Error&rdquo; issue links on every model page</li>
          <li>Zero paywalls on core hardware compatibility &amp; license checks</li>
        </ul>
        <div class="btn-row">
          <a class="btn" href="https://github.com/{esc(GITHUB_REPO)}" target="_blank" rel="noopener">View Repository on GitHub &rarr;</a>
          <a class="btn" href="../contact/">Submit a Model Update &rarr;</a>
        </div>
      </div>
    </div>
    """
    write_html(
        "/sponsor",
        render_page(
            rel_path="/sponsor/",
            title=f"Sponsor {SITE_NAME} — Reach Open Voice & Video AI Builders",
            description="Native sponsorship placements for Cloud GPU providers, serverless inference APIs, and local AI developer tools on Open Voice & Video AI Radar.",
            body_html=sponsor_body,
            breadcrumbs=[("Home", "/"), ("Sponsor", "/sponsor/")],
        ),
        sitemap_urls,
        priority="0.7",
    )

    # 2. /about/ — Methodology, 5-Agent Pipeline & FTC Affiliate Disclosure (AdSense E-E-A-T)
    agent_rows = "".join(
        f'<tr><td><strong>{esc(a["agent"])}</strong></td><td>{esc(a["role"])}</td><td class="mono">{esc(a["sources"])}</td></tr>'
        for a in data.get("agent_status", [])
    )
    about_body = f"""
    <h1>About VoiceVideoRadar (voicevideoradar.com) &amp; Our Automated Methodology</h1>
    <p class="lead"><strong>VoiceVideoRadar</strong> (voicevideoradar.com) is an independent, daily-updated directory of open-source Voice (TTS, Voice Cloning, STT, Speech-to-Speech), Video Generation, and Music AI models so creators and developers can quickly verify commercial licensing and local hardware compatibility.</p>

    <h2>How Our 5-Agent Automated Pipeline Works</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Agent</th><th>Responsibility</th><th>Public Data Sources</th></tr></thead>
        <tbody>{agent_rows}</tbody>
      </table>
    </div>

    <h2>Hardware Compatibility &amp; License Auditing Standards</h2>
    <div class="card">
      <p style="margin-top:0;"><strong>Estimated vs. Curated Specs:</strong> Models auto-discovered from Hugging Face are explicitly labeled <em>Heuristic Auto-Estimate</em>; flagship models are labeled <em>Curated Spec</em>. Minimum and recommended VRAM/RAM baselines are derived from parameter counts, <code>safetensors</code> weight footprints, and FP16/FP8/Q4 quantization overhead. Actual memory usage varies by backend (ComfyUI, vLLM, MLX) and clip length.</p>
      <p><strong>Split License Auditing:</strong> Many open-source repositories pair permissive code (MIT / Apache-2.0) with non-commercial, revenue-capped, or geographically restricted weights. Every model dossier links directly to the upstream Hugging Face model card or GitHub repository so you can verify exact license terms before shipping.</p>
      <p style="margin-bottom:0;"><strong>Scope &amp; Affiliate Disclosure:</strong> This site indexes exclusively public open-source Voice, Video, and Music AI software (explicitly excluding clinical, medical, pharma, biotech, and financial models). Outbound cloud GPU links may include referral parameters that earn a commission at no extra cost to you.</p>
    </div>
    """
    write_html(
        "/about",
        render_page(
            rel_path="/about/",
            title="About VoiceVideoRadar — Automated Methodology & License Auditing",
            description="About VoiceVideoRadar (voicevideoradar.com): how our automated 5-agent pipeline audits Hugging Face, GitHub, and arXiv daily for open-source voice, video, and music AI models.",
            body_html=about_body,
            breadcrumbs=[("Home", "/"), ("About", "/about/")],
        ),
        sitemap_urls,
        priority="0.6",
    )

    # 3. /privacy/ — Privacy Policy (Newsletter, Cookies & Affiliates)
    privacy_body = f"""
    <h1>Privacy Policy</h1>
    <p class="lead">Effective Date: {TODAY_ISO}. This policy explains how {esc(SITE_NAME)} ({esc(SITE_URL)}) handles visitor information, newsletter subscriptions, cookies, and third-party links.</p>

    <div class="card" style="line-height:1.7;">
      <h2 style="margin-top:0;">1. Information We Collect</h2>
      <p>This website is a static public directory and does not require account registration to browse model pages, hardware guides, or comparisons. Standard server logs (such as anonymized IP address, browser type, and requested URL) may be processed by our hosting provider (Cloudflare Workers / Static Assets) to protect against abuse and maintain uptime.</p>

      <h2>2. Weekly Newsletter (beehiiv)</h2>
      <p>If you subscribe to <strong>VoiceVideoRadar Weekly</strong>, the email address you submit through the signup form is collected and processed by <a href="https://www.beehiiv.com/privacy" target="_blank" rel="noopener">beehiiv</a> solely to deliver our weekly newsletter summarizing newly audited open-source voice, video, and music AI models and license changes.</p>
      <p>We do not sell or rent subscriber email addresses. You can unsubscribe at any time using the unsubscribe link included in every email, or by emailing <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a>.</p>

      <h2>3. Advertising &amp; Cookies</h2>
      <p>We may display third-party advertisements (such as Carbon Ads or Google AdSense) to keep this resource free. Third-party vendors, including Google, use cookies to serve ads based on a user's prior visits to this website or other websites.</p>
      <p>You may opt out of personalized advertising by visiting <a href="https://www.google.com/settings/ads" target="_blank" rel="noopener">Google Ads Settings</a> or <a href="https://www.aboutads.info/choices/" target="_blank" rel="noopener">www.aboutads.info</a>.</p>

      <h2>4. Affiliate Links</h2>
      <p>Outbound links to cloud GPU providers and developer infrastructure stores may include referral parameters. Clicking those links takes you to third-party sites governed by their own privacy policies.</p>

      <h2>5. Contact</h2>
      <p style="margin-bottom:0;">For privacy inquiries or data removal requests, email <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a>.</p>
    </div>
    """
    write_html(
        "/privacy",
        render_page(
            rel_path="/privacy/",
            title=f"Privacy Policy — {SITE_NAME}",
            description=f"Privacy policy, cookie usage, and advertising disclosures for {SITE_NAME}.",
            body_html=privacy_body,
            breadcrumbs=[("Home", "/"), ("Privacy Policy", "/privacy/")],
        ),
        sitemap_urls,
        priority="0.4",
    )

    # 4. /contact/ — Corrections, License Updates & Sponsorships
    contact_body = f"""
    <h1>Contact &amp; Corrections</h1>
    <p class="lead">Spotted an updated model license, a new open-source release, or an inaccurate VRAM estimate? Open a quick GitHub issue or email us directly.</p>

    <div class="card">
      <p style="margin-top:0;"><strong>Fastest Way to Flag a Model Error:</strong> <a href="https://github.com/{esc(GITHUB_REPO)}/issues/new" target="_blank" rel="noopener">Open a GitHub Correction Issue &rarr;</a></p>
      <p><strong>General Inquiries &amp; Sponsorships:</strong> <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a></p>
      <p><strong>Model Maintainers:</strong> If your open-source voice, video, or audio model recently switched to a permissive license (MIT / Apache-2.0) or released a smaller quantized checkpoint, send the official Hugging Face or GitHub link and we will verify and update the listing.</p>
      <p style="margin-bottom:0;"><strong>Compliance Notice:</strong> {esc(SITE_NAME)} indexes exclusively public open-source software repositories and academic papers in Voice, Video, and Music AI. It does not cover healthcare, biotech, or financial domains and does not provide legal, financial, or medical advice.</p>
    </div>
    """
    write_html(
        "/contact",
        render_page(
            rel_path="/contact/",
            title=f"Contact — {SITE_NAME}",
            description=f"Contact {SITE_NAME} for model corrections, license updates, or general inquiries.",
            body_html=contact_body,
            breadcrumbs=[("Home", "/"), ("Contact", "/contact/")],
        ),
        sitemap_urls,
        priority="0.4",
    )


def write_sitemap_and_robots(sitemap_urls: list[tuple[Any, ...]]) -> None:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for item in sitemap_urls:
        if len(item) == 3:
            url, prio, lastmod = item
        else:
            url, prio = item
            lastmod = TODAY_ISO
        lines.append(f"  <url><loc>{esc(url)}</loc><lastmod>{esc(lastmod)}</lastmod><priority>{prio}</priority></url>")
    lines.append("</urlset>")
    (SITE_DIR / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    robots = "\n".join([
        "User-agent: *",
        "Allow: /",
        "",
        "User-agent: Googlebot",
        "Allow: /",
        "",
        "User-agent: OAI-SearchBot",
        "Allow: /",
        "",
        "User-agent: PerplexityBot",
        "Allow: /",
        "",
        "User-agent: ClaudeBot",
        "Allow: /",
        "",
        f"Sitemap: {SITE_URL}/sitemap.xml",
        "",
    ])
    (SITE_DIR / "robots.txt").write_text(robots, encoding="utf-8")

    # Auto-generate ads.txt for Google AdSense verification
    ads = MONETIZATION.get("ads") or {}
    pub_id = (ads.get("adsense_publisher_id") or "").strip().replace("ca-", "")
    if pub_id:
        ads_txt = f"google.com, {pub_id}, DIRECT, f08c47fec0942fa0\n"
    else:
        ads_txt = "# Replace with your Google AdSense publisher ID in monetization.json (e.g. ca-pub-1234567890123456)\n# google.com, pub-0000000000000000, DIRECT, f08c47fec0942fa0\n"
    (SITE_DIR / "ads.txt").write_text(ads_txt, encoding="utf-8")

    # Cloudflare Pages security & caching headers
    cf_headers = """/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin

/assets/*
  Cache-Control: public, max-age=31536000, immutable
"""
    (SITE_DIR / "_headers").write_text(cf_headers, encoding="utf-8")


def write_redirects(models: list[dict[str, Any]]) -> None:
    """Auto-generates Cloudflare Workers Static Assets _redirects for merged model variants."""
    lines = [
        "# Auto-generated 301 redirects for merged model family variants -> canonical parent pages",
    ]
    seen_variants: set[str] = set()
    for m in models:
        p_slug = m["slug"]
        for v in m.get("variants") or []:
            v_slug = (v.get("slug") or "").strip()
            if not v_slug or v_slug == p_slug or v_slug in seen_variants:
                continue
            if (SITE_DIR / "models" / v_slug / "index.html").exists():
                continue
            seen_variants.add(v_slug)
            lines.append(f"/models/{v_slug} /models/{p_slug}/ 301")
            lines.append(f"/models/{v_slug}/ /models/{p_slug}/ 301")
    (SITE_DIR / "_redirects").write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_api_radar_data() -> dict[str, Any]:
    api_dir = ROOT / "data" / "api_radar"
    out: dict[str, Any] = {
        "meta": {},
        "models": [],
        "routes": [],
        "deprecations": [],
        "deprecation_events": [],
        "snapshots": [],
        "runpod_gpu_baselines": [],
    }
    models_p = api_dir / "api_models.json"
    routes_p = api_dir / "api_routes.json"
    deps_p = api_dir / "api_deprecations.json"
    dep_ev_p = api_dir / "api_deprecation_events.jsonl"
    t2_p = api_dir / "tier2_page_hashes.json"
    snaps_p = api_dir / "api_price_snapshots.jsonl"

    if models_p.exists():
        d = json.loads(models_p.read_text(encoding="utf-8"))
        out["meta"] = d.get("meta") or {}
        out["models"] = d.get("models") or []
    if routes_p.exists():
        out["routes"] = (json.loads(routes_p.read_text(encoding="utf-8"))).get("routes") or []
    if deps_p.exists():
        out["deprecations"] = (json.loads(deps_p.read_text(encoding="utf-8"))).get("deprecations") or []
    if dep_ev_p.exists():
        out["deprecation_events"] = [
            json.loads(line)
            for line in dep_ev_p.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    if t2_p.exists():
        out["runpod_gpu_baselines"] = (json.loads(t2_p.read_text(encoding="utf-8"))).get("runpod_gpu_baselines") or []
    if snaps_p.exists():
        out["snapshots"] = [
            json.loads(line)
            for line in snaps_p.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    return out


def write_csv_downloads(
    local_data: dict[str, Any],
    api_data: dict[str, Any],
    out_dir: Path | None = None,
) -> dict[str, int]:
    """Exports 4 static CSV sheets (Python stdlib csv only) under site/downloads/."""
    target_dir = out_dir or (SITE_DIR / "downloads")
    target_dir.mkdir(parents=True, exist_ok=True)

    def _write_csv(filename: str, headers: list[str], rows: list[list[Any]]) -> int:
        out_path = target_dir / filename
        with out_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)
        return len(rows)

    api_by_slug = {m["slug"]: m for m in (api_data.get("models") or [])}
    routes = api_data.get("routes") or []
    counts: dict[str, int] = {}

    # 1. video-api-pricing.csv
    video_routes = sorted(
        [r for r in routes if r.get("normalized_unit") == "usd_per_min_video"],
        key=lambda x: (float(x.get("normalized_price_usd") or 0), str(x.get("model_slug") or ""), str(x.get("provider_id") or "")),
    )
    counts["video-api-pricing.csv"] = _write_csv(
        "video-api-pricing.csv",
        [
            "model_slug",
            "model_name",
            "provider",
            "endpoint_id",
            "resolution",
            "includes_audio",
            "raw_unit",
            "raw_price_usd",
            "normalized_usd_per_min",
            "min_monthly_commitment_usd",
            "credits_expire",
            "source_url",
            "last_verified_at",
        ],
        [
            [
                r.get("model_slug", ""),
                api_by_slug.get(r.get("model_slug", ""), {}).get("name", r.get("model_slug", "")),
                r.get("provider_id", ""),
                r.get("endpoint_id", ""),
                r.get("resolution") or "Standard",
                r.get("includes_audio") if r.get("includes_audio") is not None else "",
                r.get("raw_unit", ""),
                r.get("raw_price_usd", ""),
                r.get("normalized_price_usd", ""),
                int(r.get("min_monthly_commitment_usd") or 0),
                bool(r.get("credits_expire", False)),
                r.get("source_url", ""),
                r.get("last_verified_at", ""),
            ]
            for r in video_routes
        ],
    )

    # 2. voice-api-pricing.csv (all TTS + STT routes with explicit modality column)
    voice_routes = sorted(
        [r for r in routes if r.get("normalized_unit") == "usd_per_10min_voice"],
        key=lambda x: (
            str(api_by_slug.get(x.get("model_slug", ""), {}).get("modality", "voice_tts")),
            float(x.get("normalized_price_usd") or 0),
            str(x.get("provider_id") or ""),
        ),
    )
    counts["voice-api-pricing.csv"] = _write_csv(
        "voice-api-pricing.csv",
        [
            "modality",
            "model_slug",
            "model_name",
            "provider",
            "endpoint_id",
            "raw_unit",
            "raw_price_usd",
            "normalized_usd_per_10min",
            "min_monthly_commitment_usd",
            "credits_expire",
            "source_url",
            "last_verified_at",
        ],
        [
            [
                api_by_slug.get(r.get("model_slug", ""), {}).get("modality", "voice_tts"),
                r.get("model_slug", ""),
                api_by_slug.get(r.get("model_slug", ""), {}).get("name", r.get("model_slug", "")),
                r.get("provider_id", ""),
                r.get("endpoint_id", ""),
                r.get("raw_unit", ""),
                r.get("raw_price_usd", ""),
                r.get("normalized_price_usd", ""),
                int(r.get("min_monthly_commitment_usd") or 0),
                bool(r.get("credits_expire", False)),
                r.get("source_url", ""),
                r.get("last_verified_at", ""),
            ]
            for r in voice_routes
        ],
    )

    # 3. api-deprecations.csv
    deprecations = api_data.get("deprecations") or []
    counts["api-deprecations.csv"] = _write_csv(
        "api-deprecations.csv",
        [
            "provider",
            "model_name",
            "endpoint_id",
            "announced_date",
            "sunset_date",
            "status",
            "replacement_model_slug",
            "still_hosted_on",
            "source_url",
        ],
        [
            [
                d.get("provider_id", ""),
                d.get("model_name", ""),
                d.get("endpoint_id", ""),
                d.get("announced_date", ""),
                d.get("sunset_date", ""),
                d.get("status", ""),
                d.get("replacement_model_slug") or "",
                "; ".join(d.get("still_hosted_on") or []),
                d.get("source_url", ""),
            ]
            for d in deprecations
        ],
    )

    # 4. commercial-safe-local-models.csv
    status_rank = {
        "commercial_safe": 0,
        "geo_or_revenue_cap": 1,
        "needs_review": 2,
        "split_non_commercial": 3,
        "archived_non_commercial": 4,
    }
    local_sorted = sorted(
        local_data.get("models") or [],
        key=lambda m: (status_rank.get(str(m.get("commercial_status") or ""), 5), str(m.get("name") or "").lower()),
    )

    def _fmt_hw(val: Any) -> Any:
        return "Not verified yet" if val is None or val == "" else val

    counts["commercial-safe-local-models.csv"] = _write_csv(
        "commercial-safe-local-models.csv",
        [
            "model_name",
            "slug",
            "modality",
            "min_vram_gb",
            "recommended_vram_gb",
            "mac_ram_gb",
            "code_license",
            "weights_license",
            "commercial_status",
            "geo_restrictions",
            "source_url",
            "last_verified_at",
        ],
        [
            [
                m.get("name", ""),
                m.get("slug", ""),
                m.get("category", ""),
                _fmt_hw(m.get("min_vram_gb")),
                _fmt_hw(m.get("recommended_vram_gb")),
                _fmt_hw(m.get("mac_ram_gb")),
                m.get("code_license") or "Not verified yet",
                m.get("weights_license") or "Not verified yet",
                m.get("commercial_status", ""),
                m.get("geo_restrictions") or "None",
                m.get("license_source_url") or "",
                m.get("license_checked_at") or "",
            ]
            for m in local_sorted
        ],
    )
    return counts


def main() -> None:
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    if SITE_DIR.exists():
        shutil.rmtree(SITE_DIR)
    (SITE_DIR / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CSS_SRC, SITE_DIR / "assets" / "styles.css")
    if ICONS_DIR.exists():
        for root_icon in (
            "favicon.ico",
            "favicon.svg",
            "favicon-48x48.png",
            "favicon-96x96.png",
            "apple-touch-icon.png",
            "site.webmanifest",
        ):
            src = ICONS_DIR / root_icon
            if src.exists():
                shutil.copy2(src, SITE_DIR / root_icon)
        for asset_icon in ("logo-192.png", "logo-512.png"):
            src = ICONS_DIR / asset_icon
            if src.exists():
                shutil.copy2(src, SITE_DIR / "assets" / asset_icon)

    sitemap_urls: list[tuple[Any, ...]] = []
    models = data["models"]
    pairs = build_comparison_pairs(models)
    guide_plans = [select_guide_data(g, models) for g in COMPARISON_GUIDES]

    model_to_guides: dict[str, list[dict[str, Any]]] = {}
    for plan in guide_plans:
        for fm in plan["featured_models"]:
            model_to_guides.setdefault(fm["slug"], []).append(plan["guide"])

    generate_homepage(data, pairs, sitemap_urls)
    generate_model_pages(models, pairs, sitemap_urls, model_to_guides=model_to_guides)
    generate_hardware_fit_pages(models, sitemap_urls)
    generate_hardware_hubs(models, sitemap_urls)
    generate_comparison_pages(pairs, sitemap_urls)
    generate_category_and_paper_pages(data, sitemap_urls)
    generate_papers_page(data, sitemap_urls)
    generate_comparison_guides(guide_plans, sitemap_urls)
    generate_trust_and_monetization_pages(data, sitemap_urls)

    api_data = load_api_radar_data()
    api_page_count = 0
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "scripts"))
    from api_radar_pages import API_RADAR_NEW_URLS, build_changes_rss, generate_api_radar_pages
    if api_data["models"]:
        generate_api_radar_pages(
            data,
            api_data,
            sitemap_urls,
            {
                "site_url": SITE_URL,
                "render_page": render_page,
                "write_html": write_html,
                "render_newsletter_section": render_newsletter_section,
                "license_badge": license_badge,
                "render_license_verdict": render_license_verdict,
                "fmt_vram_pair": fmt_vram_pair,
                "fmt_mac_ram": fmt_mac_ram,
                "fmt_num": fmt_num,
                "editorial_disclosure": EDITORIAL_DISCLOSURE,
            },
        )
        api_page_count = len(API_RADAR_NEW_URLS)

    feed_dir = SITE_DIR / "feed"
    feed_dir.mkdir(parents=True, exist_ok=True)
    rss_xml = build_changes_rss(
        SITE_URL,
        api_data["snapshots"],
        api_data["deprecation_events"],
        api_data["meta"].get("generated_at"),
        api_by_slug={m["slug"]: m for m in api_data["models"]},
    )
    (feed_dir / "changes.xml").write_text(rss_xml, encoding="utf-8")

    csv_counts = write_csv_downloads(data, api_data)
    print(f"[CSV EXPORTS] " + " | ".join(f"{k}={v}" for k, v in csv_counts.items()))

    write_sitemap_and_robots(sitemap_urls)
    write_redirects(models)

    total_html = sum(1 for _ in SITE_DIR.rglob("*.html"))
    mode = "FULL (long-tail indexed)" if INDEX_LONG_TAIL else "LAUNCH THROTTLE (core indexed, long-tail noindex & omitted from sitemap)"
    print(
        f"[SEO BUILD COMPLETE] Mode: {mode} | "
        f"Total HTML pages: {total_html} | Indexed in sitemap.xml: {len(sitemap_urls)} "
        f"(1 home + {len(models)} models + {len(DEVICES)+1} hardware hubs + {len(CATEGORY_SLUGS)} categories + {len(COMPARISON_GUIDES)} guides + {api_page_count} api-radar + 1 papers + 4 trust/sponsor"
        f"{f' + {len(models)*len(DEVICES)} fit + {len(pairs)+1} compare' if INDEX_LONG_TAIL else ''})."
    )


if __name__ == "__main__":
    main()

