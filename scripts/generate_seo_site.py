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

import datetime as dt
import html
import itertools
import json
import os
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_JSON = ROOT / "data" / "radar_data.json"
MONETIZATION_JSON = ROOT / "monetization.json"
CSS_SRC = ROOT / "templates" / "styles.css"
SITE_DIR = ROOT / "site"

SITE_NAME = "Open Voice & Video AI Radar"
TODAY_ISO = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
YEAR = dt.datetime.now(dt.timezone.utc).strftime("%Y")


def load_monetization_config() -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if MONETIZATION_JSON.exists():
        cfg = json.loads(MONETIZATION_JSON.read_text(encoding="utf-8"))
    # Allow GitHub Actions / hosting env vars to override without editing files
    if os.getenv("SITE_URL"):
        cfg["site_url"] = os.getenv("SITE_URL")
    ads = cfg.setdefault("ads", {})
    if os.getenv("ADSENSE_PUB_ID"):
        ads["adsense_publisher_id"] = os.getenv("ADSENSE_PUB_ID")
    if os.getenv("ADSENSE_SLOT_INLINE"):
        ads["adsense_slot_inline"] = os.getenv("ADSENSE_SLOT_INLINE")
    if os.getenv("CARBON_SERVE_ID"):
        ads["carbon_serve_id"] = os.getenv("CARBON_SERVE_ID")
    aff = cfg.setdefault("affiliates", {})
    if os.getenv("AMAZON_TAG"):
        aff.setdefault("amazon", {})["associate_tag"] = os.getenv("AMAZON_TAG")
    if os.getenv("RUNPOD_AFFILIATE_URL"):
        aff.setdefault("cloud_gpu", {})["primary_url"] = os.getenv("RUNPOD_AFFILIATE_URL")
    if os.getenv("STRIPE_PAYMENT_LINK"):
        cfg.setdefault("pro_alerts", {})["stripe_payment_link"] = os.getenv("STRIPE_PAYMENT_LINK")
    return cfg


MONETIZATION = load_monetization_config()
SITE_URL = (MONETIZATION.get("site_url") or "https://voicevideoradar.com").rstrip("/")
CONTACT_EMAIL = MONETIZATION.get("contact_email") or "hello@voicevideoradar.com"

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


def esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def fmt_num(n: int) -> str:
    if not n:
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def license_badge(status: str) -> tuple[str, str]:
    if status == "commercial_safe":
        return "Commercial-Safe (US & EU)", "badge-success"
    if status == "geo_or_revenue_cap":
        return "Geo / Revenue Cap", "badge-warning"
    if status == "split_non_commercial":
        return "Split: Non-Commercial Weights", "badge-danger"
    return "Legacy Non-Commercial Trap", "badge-danger"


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
    p_name = cg.get("primary_name", "RunPod Cloud GPUs")
    p_url = cg.get("primary_url", "https://www.runpod.io/")
    s_name = cg.get("secondary_name", "Vast.ai Spot GPUs")
    s_url = cg.get("secondary_url", "https://vast.ai/")
    disc = aff.get("disclosure_short", "Affiliate link: may earn a commission at no extra cost to you.")
    return f"""
    <div class="sponsor-slot">
      <div>
        <strong>Run {esc(model_name)} without buying a GPU:</strong> <span class="mono">{esc(cloud_tier)}</span>
        <div class="sponsor-meta">{esc(disc)}</div>
      </div>
      <div class="btn-row" style="margin-top:0;">
        <a class="btn btn-primary" href="{esc(p_url)}" target="_blank" rel="sponsored noopener">Launch on {esc(p_name)} &rarr;</a>
        <a class="btn" href="{esc(s_url)}" target="_blank" rel="sponsored noopener">{esc(s_name)}</a>
      </div>
    </div>
    """


def render_hardware_upgrade_card(device_key: str) -> str:
    aff = MONETIZATION.get("affiliates") or {}
    if not aff.get("enabled", True):
        return ""
    amz = aff.get("amazon") or {}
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


def render_page(
    *,
    rel_path: str,
    title: str,
    description: str,
    body_html: str,
    breadcrumbs: list[tuple[str, str]] | None = None,
    extra_json_ld: list[dict[str, Any]] | None = None,
    extra_scripts: str = "",
) -> str:
    canonical = f"{SITE_URL}{rel_path}"
    depth = rel_path.strip("/").count("/") + (1 if rel_path != "/" and not rel_path.endswith(".html") else 0)
    css_href = ("../" * depth) + "assets/styles.css" if depth > 0 else "assets/styles.css"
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

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}" />
  <link rel="canonical" href="{esc(canonical)}" />
  <meta property="og:title" content="{esc(title)}" />
  <meta property="og:description" content="{esc(description)}" />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="{esc(canonical)}" />
  <meta name="twitter:card" content="summary" />
  <link rel="stylesheet" href="{esc(css_href)}" />
  {head_ad}
  {"".join(ld_blocks)}
</head>
<body>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand" href="{esc(root_prefix or './')}">Open Voice &amp; Video AI Radar</a>
      <nav class="nav-links" aria-label="Primary Navigation">
        <a href="{esc(root_prefix or './')}">All Models</a>
        <a href="{esc(root_prefix)}hardware/">Can My PC Run It?</a>
        <a href="{esc(root_prefix)}compare/">Comparisons</a>
        <a href="{esc(root_prefix)}category/video-generation/">Video AI</a>
        <a href="{esc(root_prefix)}category/voice-cloning/">Voice AI</a>
        <a href="{esc(root_prefix)}category/music-audio-gen/">Music AI</a>
        <a href="{esc(root_prefix)}alerts/">Pro Alerts</a>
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
    <div class="container footer-grid">
      <div>
        <strong>{esc(SITE_NAME)}</strong> · Automated daily index of open-source Voice, Video &amp; Music AI models (Hugging Face, GitHub, arXiv).
        <br />Always verify official repository LICENSE files before commercial distribution. Some cloud GPU &amp; hardware links are affiliate links. Updated {TODAY_ISO}.
      </div>
      <div>
        <a href="{esc(root_prefix)}about/">About</a> ·
        <a href="{esc(root_prefix)}privacy/">Privacy Policy</a> ·
        <a href="{esc(root_prefix)}contact/">Contact</a> ·
        <a href="{esc(root_prefix)}alerts/">Pro Alerts</a> ·
        <a href="{esc(root_prefix)}sitemap.xml">Sitemap</a>
      </div>
    </div>
  </footer>
  {extra_scripts}
</body>
</html>
"""


def write_html(rel_dir: str, content: str, sitemap_urls: list[tuple[str, str]], priority: str = "0.7") -> None:
    if rel_dir == "/":
        out = SITE_DIR / "index.html"
        canonical_path = "/"
    else:
        clean = rel_dir.strip("/")
        out = SITE_DIR / clean / "index.html"
        canonical_path = f"/{clean}/"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    sitemap_urls.append((f"{SITE_URL}{canonical_path}", priority))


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


def generate_homepage(data: dict[str, Any], pairs: list[tuple[dict[str, Any], dict[str, Any]]], sitemap_urls: list[tuple[str, str]]) -> None:
    models = data["models"]
    stats = data["stats"]

    total_seo_pages = (
        1
        + len(models)
        + (len(models) * len(DEVICES))
        + (len(DEVICES) + 1)
        + (len(pairs) + 1)
        + len(CATEGORY_SLUGS)
        + 1
        + 4
    )
    auto_count = stats.get("auto_discovered_count", sum(1 for m in models if m.get("auto_discovered")))

    kpi_html = f"""
    <div class="grid grid-4" style="margin-bottom:20px;">
      <div class="card"><div class="kpi-label">HF Downloads (30d)</div><div class="kpi-value">{fmt_num(stats['total_hf_downloads_30d'])}</div><div class="kpi-sub">Live weight pulls across open repos</div></div>
      <div class="card"><div class="kpi-label">Tracked Models</div><div class="kpi-value">{stats['total_models']}</div><div class="kpi-sub">{auto_count} auto-discovered via HF Agent</div></div>
      <div class="card"><div class="kpi-label">Commercial-Safe</div><div class="kpi-value">{stats['commercial_safe_count']} / {stats['total_models']}</div><div class="kpi-sub">{stats['non_commercial_trap_count']} NC traps · {stats['geo_or_rev_cap_count']} geo/rev caps</div></div>
      <div class="card"><div class="kpi-label">SEO Pages Live</div><div class="kpi-value">{total_seo_pages:,}</div><div class="kpi-sub">{len(models)*len(DEVICES)} fit · {len(pairs)} compare pages</div></div>
    </div>
    """

    hw_pills = "".join(
        f'<a class="pill-link" href="hardware/{d["slug"]}/"><strong>{esc(d["short"])}</strong> · {esc(d["spec"].split("·")[0].strip())}</a>'
        for d in DEVICES
    )

    rows_html = []
    for m in models:
        lbl, cls = license_badge(m["commercial_status"])
        gh = m["live_metrics"]["github"]
        hf = m["live_metrics"]["huggingface"]
        vram_txt = "CPU / 0 GB" if m["min_vram_gb"] == 0 else f'{m["min_vram_gb"]} GB min'
        auto_tag = ' <span class="badge badge-neutral" style="font-size:11px;padding:1px 6px;">HF Auto</span>' if m.get("auto_discovered") else ""
        stars_disp = f"{gh['stars']:,}" if gh["stars"] > 0 else "—"
        rows_html.append(
            f"""
            <tr data-search="{esc((m['name'] + ' ' + m['category'] + ' ' + m['replaces_saas'] + ' ' + m['code_license'] + ' ' + m['weights_license']).lower())}"
                data-cat="{esc(m['category'])}"
                data-comm="{esc(m['commercial_status'])}">
              <td>
                <a href="models/{m['slug']}/"><strong>{esc(m['name'])}</strong></a>{auto_tag}
                <div style="font-size:12px;color:var(--muted);">Replaces: {esc(m['replaces_saas'])}</div>
              </td>
              <td><a href="category/{CATEGORY_SLUGS[m['category']]}/">{esc(m['category'])}</a></td>
              <td><span class="badge {cls}">{esc(lbl)}</span><div style="font-size:12px;color:var(--muted);margin-top:3px;">{esc(m['code_license'])} / {esc(m['weights_license'][:28])}</div></td>
              <td class="mono">{esc(vram_txt)}<div style="font-size:12px;color:var(--muted);font-family:var(--font-sans);">Mac {m['mac_ram_gb']}GB+</div></td>
              <td class="num">{fmt_num(hf['downloads_30d'])}</td>
              <td class="num">{stars_disp}</td>
              <td class="num"><strong>{m['live_metrics']['momentum_score']}</strong></td>
              <td><a href="can-it-run/macbook-16gb/{m['slug']}/">Mac 16GB?</a> · <a href="can-it-run/rtx-4060-8gb/{m['slug']}/">RTX 8GB?</a></td>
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
      <h1>Open Voice, Audio &amp; Video AI Model Radar ({YEAR})</h1>
      <p class="lead">
        Compare open-source alternatives to ElevenLabs, Sora, Runway, Suno, and Deepgram—auto-discovered from Hugging Face and audited daily for non-commercial weight traps, EU/UK geographic bans, and exact Mac/GPU compatibility.
      </p>
      {kpi_html}
    </section>

    <section class="card" style="margin-bottom:22px;">
      <h2 style="margin-top:0;">Can My Machine Run It? — Browse by Hardware</h2>
      <p style="font-size:13.5px;color:var(--muted);margin-top:0;">Pick your laptop, Mac, or GPU to see every voice, music, and video AI model that runs locally vs. needs cloud compute.</p>
      <div class="pill-grid">{hw_pills}</div>
    </section>

    <section>
      <h2>Live Open Model Index ({len(models)} Models)</h2>
      <div class="filter-bar">
        <input id="home-search" type="search" placeholder="Filter by model, 'ElevenLabs', 'Sora', 'Suno', Apache-2.0..." />
        <select id="home-cat">
          <option value="ALL">All Categories</option>
          {"".join(f'<option value="{esc(c)}">{esc(c)}</option>' for c in CATEGORY_SLUGS)}
        </select>
        <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="home-comm" type="checkbox" /> Commercial-Safe Only
        </label>
      </div>
      <div class="table-wrap">
        <table>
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
    {render_ad_slot("adsense_slot_inline")}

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
        const cm = document.getElementById('home-comm');
        const rows = Array.from(document.querySelectorAll('#home-tbody tr'));
        function apply(){
          const q = (s.value || '').trim().toLowerCase();
          rows.forEach(r => {
            const okQ = !q || r.dataset.search.includes(q);
            const okC = c.value === 'ALL' || r.dataset.cat === c.value;
            const okM = !cm.checked || r.dataset.comm === 'commercial_safe';
            r.style.display = (okQ && okC && okM) ? '' : 'none';
          });
        }
        s.addEventListener('input', apply);
        c.addEventListener('change', apply);
        cm.addEventListener('change', apply);
      })();
    </script>
    """

    html_doc = render_page(
        rel_path="/",
        title=f"Open Voice & Video AI Radar ({YEAR}) — Free License & GPU Compatibility Index",
        description="Live directory of open-source TTS, voice cloning, speech-to-text, music, and AI video models auto-discovered daily and audited for commercial licensing and exact Mac/GPU compatibility.",
        body_html=body,
        extra_scripts=script,
    )
    write_html("/", html_doc, sitemap_urls, priority="1.0")


def generate_model_pages(
    models: list[dict[str, Any]],
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    sitemap_urls: list[tuple[str, str]],
) -> None:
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
        gh_kpi_val = f"{gh['stars']:,}" if gh["stars"] > 0 else f"{hf['likes']:,} likes"
        gh_kpi_lbl = "GitHub Stars" if gh["stars"] > 0 else "HF Community Likes"

        body = f"""
        <h1>{esc(m['name'])}: License, VRAM &amp; Hardware Guide ({YEAR})</h1>
        <p class="lead">{esc(m['summary'])}</p>

        <div class="grid grid-4">
          <div class="card"><div class="kpi-label">Commercial Status</div><div style="margin-top:6px;"><span class="badge {cls}">{esc(lbl)}</span></div><div class="kpi-sub">{esc(m['geo_restrictions'])}</div></div>
          <div class="card"><div class="kpi-label">Min / Rec VRAM</div><div class="kpi-value">{m['min_vram_gb']} / {m['recommended_vram_gb']} GB</div><div class="kpi-sub">Mac {m['mac_ram_gb']} GB+ unified RAM</div></div>
          <div class="card"><div class="kpi-label">{gh_kpi_lbl}</div><div class="kpi-value">{gh_kpi_val}</div><div class="kpi-sub">Momentum Score: {m['live_metrics']['momentum_score']}/100</div></div>
          <div class="card"><div class="kpi-label">HF 30d Downloads</div><div class="kpi-value">{fmt_num(hf['downloads_30d'])}</div><div class="kpi-sub">Replaces: {esc(m['replaces_saas'])}</div></div>
        </div>

        <h2>Commercial &amp; Geographic License Audit</h2>
        <div class="card">
          <div class="grid grid-2">
            <div><strong>Code License:</strong> <span class="mono">{esc(m['code_license'])}</span></div>
            <div><strong>Model Weights License:</strong> {esc(m['weights_license'])}</div>
            <div><strong>Geographic / Revenue Rules:</strong> {esc(m['geo_restrictions'])}</div>
            <div><strong>Languages:</strong> {esc(m['languages_count'])}</div>
          </div>
          <p style="margin:12px 0 0;color:var(--muted);">{esc(m['license_notes'])}</p>
          <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;">{feat_pills}</div>
          <div class="btn-row">
            {gh_btn}
            {hf_btn}
            <a class="btn" href="{esc(m['paper_url'])}" target="_blank" rel="noopener">Paper / Docs &rarr;</a>
          </div>
        </div>

        <h2>Can Your Computer Run {esc(m['name'])}?</h2>
        <div class="grid grid-3">{"".join(hw_cards)}</div>

        {render_cloud_affiliate_card(m['name'], m['cloud_gpu_tier'])}
        {render_ad_slot("adsense_slot_inline")}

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
            "license": m["weights_license"],
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        }

        html_doc = render_page(
            rel_path=f"/models/{m['slug']}/",
            title=f"{m['name']} ({YEAR}): Commercial License, VRAM Requirements & Alternatives",
            description=f"{m['name']} by {m['organization']}: {lbl}. Requires {m['min_vram_gb']}GB min VRAM (Mac {m['mac_ram_gb']}GB+). Check hardware compatibility and comparisons.",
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
                  <div style="font-size:12.5px;color:var(--muted);margin-top:6px;">{esc(alt['category'])} · Min {alt['min_vram_gb']} GB VRAM · {esc(license_badge(alt['commercial_status'])[0])}</div>
                </div>
                """
                for alt in alts[:4]
            )

            other_hw = "".join(
                f'<a class="pill-link" href="../../{od["slug"]}/{m["slug"]}/">{esc(od["short"])}: {esc(fit_info(m["hardware_fit"][od["key"]])[0])}</a>'
                for od in DEVICES
                if od["slug"] != d["slug"]
            )

            faq_items = [
                (
                    f"Can {d['name']} run {m['name']} locally?",
                    f"{v_title}. {m['name']} requires at least {m['min_vram_gb']} GB VRAM (recommended {m['recommended_vram_gb']} GB VRAM, or {m['mac_ram_gb']} GB+ unified RAM on Apple Silicon). {v_desc}",
                ),
                (
                    f"Is {m['name']} free for commercial use?",
                    f"{lic_lbl}. Code license is {m['code_license']} and model weights license is {m['weights_license']}. {m['license_notes']}",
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
            <h1>Can {esc(d['name'])} Run {esc(m['name'])}? ({YEAR} Benchmark &amp; VRAM Guide)</h1>
            <p class="lead">Hardware compatibility verdict, exact memory requirements, commercial licensing check, and local alternatives for running <strong>{esc(m['name'])}</strong> on a <strong>{esc(d['name'])}</strong>.</p>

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
                  <tr><th>{esc(m['name'])} Minimum Spec</th><td class="mono">{'CPU-Only (0 GB VRAM)' if m['min_vram_gb'] == 0 else str(m['min_vram_gb']) + ' GB VRAM'} · Recommended: {m['recommended_vram_gb']} GB VRAM · Mac: {m['mac_ram_gb']} GB+ RAM</td></tr>
                  <tr><th>Commercial License</th><td><span class="badge {lic_cls}">{esc(lic_lbl)}</span> — {esc(m['weights_license'])}</td></tr>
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
            """

            html_doc = render_page(
                rel_path=f"/can-it-run/{d['slug']}/{m['slug']}/",
                title=f"Can {d['short']} Run {m['name']}? ({YEAR} VRAM & Speed Verdict)",
                description=f"{v_title}: Check if {d['name']} can run {m['name']} locally ({m['min_vram_gb']}GB min VRAM, Mac {m['mac_ram_gb']}GB+), plus commercial license status and faster alternatives.",
                body_html=body,
                breadcrumbs=[
                    ("Home", "/"),
                    ("Hardware Fit", "/hardware/"),
                    (d["short"], f"/hardware/{d['slug']}/"),
                    (f"{m['name']}?", f"/can-it-run/{d['slug']}/{m['slug']}/"),
                ],
                extra_json_ld=[faq_ld],
            )
            write_html(f"/can-it-run/{d['slug']}/{m['slug']}", html_doc, sitemap_urls, priority="0.8")


def generate_hardware_hubs(models: list[dict[str, Any]], sitemap_urls: list[tuple[str, str]]) -> None:
    hub_cards = []
    for d in DEVICES:
        smooth = [m for m in models if m["hardware_fit"][d["key"]] == "smooth"]
        tight = [m for m in models if m["hardware_fit"][d["key"]] == "tight"]
        cloud = [m for m in models if m["hardware_fit"][d["key"]] == "cloud"]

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
        ordered = smooth + tight + cloud
        for m in ordered:
            f_lbl, f_cls, _, _ = fit_info(m["hardware_fit"][d["key"]])
            l_lbl, l_cls = license_badge(m["commercial_status"])
            rows.append(
                f"""
                <tr>
                  <td><a href="../../can-it-run/{d['slug']}/{m['slug']}/"><strong>{esc(m['name'])}</strong></a><div style="font-size:12px;color:var(--muted);">{esc(m['category'])}</div></td>
                  <td><span class="badge {f_cls}">{esc(f_lbl)}</span></td>
                  <td><span class="badge {l_cls}">{esc(l_lbl)}</span></td>
                  <td class="mono">{m['min_vram_gb']} GB min</td>
                  <td class="num">{m['live_metrics']['github']['stars']:,}</td>
                  <td><a href="../../can-it-run/{d['slug']}/{m['slug']}/">Full Fit Guide &rarr;</a></td>
                </tr>
                """
            )

        body = f"""
        <h1>Best Open Voice &amp; Video AI Models for {esc(d['name'])} ({YEAR})</h1>
        <p class="lead">{esc(d['spec'])}. {esc(d['upgrade_note'])}</p>

        <div class="grid grid-3" style="margin-bottom:20px;">
          <div class="card"><div class="kpi-label">Runs Smoothly</div><div class="kpi-value">{len(smooth)}</div><div class="kpi-sub">Best out-of-the-box local picks</div></div>
          <div class="card"><div class="kpi-label">Tight (Quantized)</div><div class="kpi-value">{len(tight)}</div><div class="kpi-sub">Works with FP8/Q4 or offload</div></div>
          <div class="card"><div class="kpi-label">Needs Cloud GPU</div><div class="kpi-value">{len(cloud)}</div><div class="kpi-sub">Exceeds local memory ceiling</div></div>
        </div>

        {render_hardware_upgrade_card(d['key'])}

        <div class="table-wrap">
          <table>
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
        verdict_a = f"Pick <strong>{esc(a['name'])}</strong> if you want {esc(a['code_license'])}/{esc(a['weights_license'])} licensing, {a['min_vram_gb']} GB min VRAM, and {esc(a['languages_count'])}."
        verdict_b = f"Pick <strong>{esc(b['name'])}</strong> if you want {esc(b['code_license'])}/{esc(b['weights_license'])} licensing, {b['min_vram_gb']} GB min VRAM, and {esc(b['languages_count'])}."

        faq_items = [
            (
                f"Which is better for commercial use: {a['name']} or {b['name']}?",
                f"{a['name']} is rated '{la_lbl}' ({a['weights_license']}), while {b['name']} is rated '{lb_lbl}' ({b['weights_license']}). Always confirm geographic and revenue caps before shipping commercial products.",
            ),
            (
                f"Which needs less GPU VRAM: {a['name']} or {b['name']}?",
                f"{a['name']} requires at least {a['min_vram_gb']} GB VRAM (Mac {a['mac_ram_gb']} GB+), whereas {b['name']} requires at least {b['min_vram_gb']} GB VRAM (Mac {b['mac_ram_gb']} GB+).",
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
              <tr><th>Commercial Verdict</th><td><span class="badge {la_cls}">{esc(la_lbl)}</span></td><td><span class="badge {lb_cls}">{esc(lb_lbl)}</span></td></tr>
              <tr><th>Code License</th><td class="mono">{esc(a['code_license'])}</td><td class="mono">{esc(b['code_license'])}</td></tr>
              <tr><th>Weights License</th><td>{esc(a['weights_license'])}</td><td>{esc(b['weights_license'])}</td></tr>
              <tr><th>Geo / Revenue Rules</th><td>{esc(a['geo_restrictions'])}</td><td>{esc(b['geo_restrictions'])}</td></tr>
              <tr><th>Min / Rec VRAM</th><td class="mono">{a['min_vram_gb']} / {a['recommended_vram_gb']} GB</td><td class="mono">{b['min_vram_gb']} / {b['recommended_vram_gb']} GB</td></tr>
              <tr><th>MacBook 16GB Fit</th><td><a href="../../can-it-run/macbook-16gb/{a['slug']}/">{esc(fit_info(a['hardware_fit']['mac16'])[0])}</a></td><td><a href="../../can-it-run/macbook-16gb/{b['slug']}/">{esc(fit_info(b['hardware_fit']['mac16'])[0])}</a></td></tr>
              <tr><th>RTX 4060 (8GB) Fit</th><td><a href="../../can-it-run/rtx-4060-8gb/{a['slug']}/">{esc(fit_info(a['hardware_fit']['rtx8'])[0])}</a></td><td><a href="../../can-it-run/rtx-4060-8gb/{b['slug']}/">{esc(fit_info(b['hardware_fit']['rtx8'])[0])}</a></td></tr>
              <tr><th>RTX 4080 (16GB) Fit</th><td><a href="../../can-it-run/rtx-4080-16gb/{a['slug']}/">{esc(fit_info(a['hardware_fit']['rtx16'])[0])}</a></td><td><a href="../../can-it-run/rtx-4080-16gb/{b['slug']}/">{esc(fit_info(b['hardware_fit']['rtx16'])[0])}</a></td></tr>
              <tr><th>ComfyUI Support</th><td>{'Yes' if a['supports_comfyui'] else 'No'}</td><td>{'Yes' if b['supports_comfyui'] else 'No'}</td></tr>
              <tr><th>Voice Cloning / Audio Sync</th><td>Cloning: {'Yes' if a['supports_cloning'] else 'No'} · Sync Audio: {'Yes' if a['supports_synced_audio'] else 'No'}</td><td>Cloning: {'Yes' if b['supports_cloning'] else 'No'} · Sync Audio: {'Yes' if b['supports_synced_audio'] else 'No'}</td></tr>
              <tr><th>GitHub Stars</th><td class="mono">{gha['stars']:,}</td><td class="mono">{ghb['stars']:,}</td></tr>
              <tr><th>Hugging Face 30d Downloads</th><td class="mono">{fmt_num(hfa['downloads_30d'])}</td><td class="mono">{fmt_num(hfb['downloads_30d'])}</td></tr>
              <tr><th>Momentum Score</th><td class="mono"><strong>{a['live_metrics']['momentum_score']}</strong> / 100</td><td class="mono"><strong>{b['live_metrics']['momentum_score']}</strong> / 100</td></tr>
            </tbody>
          </table>
        </div>

        {render_ad_slot("adsense_slot_inline")}

        <h2>Frequently Asked Questions</h2>
        <div class="card">
          {"".join(f'<div class="faq-item"><div class="faq-q">{esc(q)}</div><p class="faq-a">{esc(ans)}</p></div>' for q, ans in faq_items)}
        </div>
        """

        html_doc = render_page(
            rel_path=f"/compare/{slug}/",
            title=f"{a['name']} vs {b['name']} ({YEAR}): License, VRAM & Speed Compared",
            description=f"Compare {a['name']} ({la_lbl}, {a['min_vram_gb']}GB VRAM) vs {b['name']} ({lb_lbl}, {b['min_vram_gb']}GB VRAM) across commercial rules, Mac/RTX hardware fit, and live adoption.",
            body_html=body,
            breadcrumbs=[("Home", "/"), ("Comparisons", "/compare/"), (f"{a['name']} vs {b['name']}", f"/compare/{slug}/")],
            extra_json_ld=[faq_ld],
        )
        write_html(f"/compare/{slug}", html_doc, sitemap_urls, priority="0.8")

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
    )
    write_html("/compare", idx_html, sitemap_urls, priority="0.85")


def generate_category_and_paper_pages(data: dict[str, Any], sitemap_urls: list[tuple[str, str]]) -> None:
    models = data["models"]
    for cat, slug in CATEGORY_SLUGS.items():
        subset = [m for m in models if m["category"] == cat]
        rows = []
        for m in subset:
            lbl, cls = license_badge(m["commercial_status"])
            rows.append(
                f"""
                <tr>
                  <td><a href="../../models/{m['slug']}/"><strong>{esc(m['name'])}</strong></a><div style="font-size:12px;color:var(--muted);">Replaces: {esc(m['replaces_saas'])}</div></td>
                  <td><span class="badge {cls}">{esc(lbl)}</span></td>
                  <td class="mono">{m['min_vram_gb']} GB min</td>
                  <td class="num">{fmt_num(m['live_metrics']['huggingface']['downloads_30d'])}</td>
                  <td class="num">{m['live_metrics']['github']['stars']:,}</td>
                  <td class="num"><strong>{m['live_metrics']['momentum_score']}</strong></td>
                </tr>
                """
            )
        body = f"""
        <h1>Best Open-Source {esc(cat)} Models ({YEAR})</h1>
        <p class="lead">Live ranked index of open {esc(cat.lower())} models verified for commercial safety, geographic restrictions, and local VRAM floors.</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Model</th><th>Commercial License</th><th>Min VRAM</th><th class="num">HF 30d</th><th class="num">GitHub ★</th><th class="num">Momentum</th></tr></thead>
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
    """Generates /alerts/ (Pro Stripe CTA), /about/, /privacy/ (AdSense-ready), and /contact/."""
    pro = MONETIZATION.get("pro_alerts") or {}
    price = pro.get("price_display", "$15 / month")
    stripe_link = pro.get("stripe_payment_link", "https://buy.stripe.com/")
    newsletter_url = pro.get("free_newsletter_url", "#")
    stats = data["stats"]

    # 1. /alerts/ — Self-Serve Pro Alerts & Free Weekly Digest (Zero Backend)
    alerts_body = f"""
    <h1>Open Voice &amp; Video AI Alerts &amp; Data Feed</h1>
    <p class="lead">Stop manually checking Hugging Face and GitHub every morning. Get instant alerts the moment a commercial-safe Apache/MIT voice, video, or music model drops for your GPU tier.</p>

    <div class="grid grid-2" style="margin-top:20px;">
      <div class="card">
        <div class="kpi-label">Free Weekly Digest</div>
        <div class="kpi-value">$0</div>
        <p style="color:var(--muted);">One concise weekly email summarizing top rising models, license warnings, and arXiv breakthroughs.</p>
        <ul style="padding-left:18px;color:var(--muted);line-height:1.8;">
          <li>Top 5 rising Voice, Video &amp; Music models</li>
          <li>New split-license &amp; EU/UK geo-restriction alerts</li>
          <li>Best sub-16 GB consumer GPU releases</li>
        </ul>
        <div class="btn-row">
          <a class="btn" href="{esc(newsletter_url)}" target="_blank" rel="noopener">Subscribe Free &rarr;</a>
        </div>
      </div>

      <div class="card" style="border-color:var(--primary);">
        <div class="kpi-label" style="color:var(--primary);">Pro Radar Alerts &amp; Data Export</div>
        <div class="kpi-value">{esc(price)}</div>
        <p style="color:var(--muted);">Built for indie studios, AI creators, and engineering teams shipping open media models in production.</p>
        <ul style="padding-left:18px;color:var(--muted);line-height:1.8;">
          <li>Instant daily alerts for new Commercial-Safe drops</li>
          <li>Full daily CSV &amp; JSON dataset access ({stats['total_models']}+ models)</li>
          <li>Custom hardware-tier &amp; license-change notifications</li>
          <li>Self-serve checkout &amp; instant cancel anytime via Stripe</li>
        </ul>
        <div class="btn-row">
          <a class="btn btn-primary" href="{esc(stripe_link)}" target="_blank" rel="noopener">Start Pro Alerts ({esc(price)}) &rarr;</a>
        </div>
      </div>
    </div>
    """
    write_html(
        "/alerts",
        render_page(
            rel_path="/alerts/",
            title=f"Pro Voice & Video AI Alerts & Data Export — {SITE_NAME}",
            description="Get automated daily alerts when commercial-safe open-source TTS, voice cloning, and AI video models drop for your exact Mac or NVIDIA GPU.",
            body_html=alerts_body,
            breadcrumbs=[("Home", "/"), ("Pro Alerts", "/alerts/")],
        ),
        sitemap_urls,
        priority="0.8",
    )

    # 2. /about/ — Methodology, 5-Agent Pipeline & FTC Affiliate Disclosure (AdSense E-E-A-T)
    agent_rows = "".join(
        f'<tr><td><strong>{esc(a["agent"])}</strong></td><td>{esc(a["role"])}</td><td class="mono">{esc(a["sources"])}</td></tr>'
        for a in data.get("agent_status", [])
    )
    about_body = f"""
    <h1>About {esc(SITE_NAME)} &amp; Our Automated Methodology</h1>
    <p class="lead">We maintain an independent, daily-updated index of open-source Voice (TTS, Voice Cloning, STT, Speech-to-Speech), Video Generation, and Music AI models so creators and developers can quickly verify commercial licensing and local hardware compatibility.</p>

    <h2>How Our 5-Agent Automated Pipeline Works</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Agent</th><th>Responsibility</th><th>Public Data Sources</th></tr></thead>
        <tbody>{agent_rows}</tbody>
      </table>
    </div>

    <h2>Hardware Compatibility &amp; License Auditing Standards</h2>
    <div class="card">
      <p style="margin-top:0;"><strong>Hardware Fit Verdicts:</strong> Minimum and recommended VRAM/RAM estimates are derived from model parameter counts, <code>safetensors</code> weight footprints, and standard 4-bit/FP8 quantization overhead. Actual performance varies by driver, backend (ComfyUI, vLLM, MLX), and clip length.</p>
      <p><strong>Split License Auditing:</strong> Many open-source repositories pair permissive code (MIT / Apache-2.0) with non-commercial, revenue-capped, or geographically restricted weights. We explicitly separate code and weights licensing and flag non-commercial traps, though this index does not constitute legal advice.</p>
      <p style="margin-bottom:0;"><strong>FTC Affiliate &amp; Ad Disclosure:</strong> This site is free to use and supported by display advertising and affiliate partnerships (such as Cloud GPU providers and Amazon Associates). When you click a cloud GPU or hardware upgrade link marked sponsored, we may earn a small commission at no extra cost to you.</p>
    </div>
    """
    write_html(
        "/about",
        render_page(
            rel_path="/about/",
            title=f"About & Methodology — {SITE_NAME}",
            description="How our automated 5-agent pipeline indexes Hugging Face, GitHub, and arXiv daily for open-source voice and video AI models.",
            body_html=about_body,
            breadcrumbs=[("Home", "/"), ("About", "/about/")],
        ),
        sitemap_urls,
        priority="0.6",
    )

    # 3. /privacy/ — Google AdSense & Cookie Compliant Privacy Policy
    privacy_body = f"""
    <h1>Privacy Policy</h1>
    <p class="lead">Effective Date: {TODAY_ISO}. This policy explains how {esc(SITE_NAME)} ({esc(SITE_URL)}) handles visitor information, cookies, and third-party advertising.</p>

    <div class="card" style="line-height:1.7;">
      <h2 style="margin-top:0;">1. Information We Collect</h2>
      <p>This website is a static public directory and does not require account registration or collect personal user data to browse model pages, hardware guides, or comparisons. Standard server logs (such as anonymized IP address, browser type, and requested URL) may be processed by our hosting provider (Cloudflare Pages / GitHub Pages / Vercel) to protect against abuse and maintain uptime.</p>

      <h2>2. Advertising &amp; Google AdSense Cookies</h2>
      <p>We may display third-party advertisements (including Google AdSense or Carbon Ads) to keep this resource free. Third-party vendors, including Google, use cookies to serve ads based on a user's prior visits to this website or other websites. Google's use of advertising cookies enables it and its partners to serve ads to you based on your visit to this site and/or other sites on the Internet.</p>
      <p>You may opt out of personalized advertising by visiting <a href="https://www.google.com/settings/ads" target="_blank" rel="noopener">Google Ads Settings</a> or <a href="https://www.aboutads.info/choices/" target="_blank" rel="noopener">www.aboutads.info</a>.</p>

      <h2>3. Affiliate Links</h2>
      <p>Outbound links to cloud GPU providers and retail hardware stores (including Amazon) may include referral parameters. Clicking those links takes you to third-party sites governed by their own privacy policies.</p>

      <h2>4. Contact</h2>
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
    <p class="lead">Spotted an updated model license, a new open-source release, or an inaccurate VRAM estimate? Reach out and our automated pipeline will refresh it on the next daily cycle.</p>

    <div class="card">
      <p style="margin-top:0;"><strong>General Inquiries &amp; Corrections:</strong> <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a></p>
      <p><strong>Model Maintainers:</strong> If your open-source voice, video, or audio model recently switched to a permissive license (MIT / Apache-2.0) or released a smaller quantized checkpoint, send the official Hugging Face or GitHub link and we will verify and update the listing.</p>
      <p style="margin-bottom:0;"><strong>Compliance Notice:</strong> {esc(SITE_NAME)} indexes exclusively public open-source software repositories and academic papers. It does not provide legal, financial, or medical advice.</p>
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


def write_sitemap_and_robots(sitemap_urls: list[tuple[str, str]]) -> None:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, prio in sitemap_urls:
        lines.append(f"  <url><loc>{esc(url)}</loc><lastmod>{TODAY_ISO}</lastmod><priority>{prio}</priority></url>")
    lines.append("</urlset>")
    (SITE_DIR / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    robots = f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n"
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


def main() -> None:
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    if SITE_DIR.exists():
        shutil.rmtree(SITE_DIR)
    (SITE_DIR / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CSS_SRC, SITE_DIR / "assets" / "styles.css")

    sitemap_urls: list[tuple[str, str]] = []
    models = data["models"]
    pairs = build_comparison_pairs(models)

    generate_homepage(data, pairs, sitemap_urls)
    generate_model_pages(models, pairs, sitemap_urls)
    generate_hardware_fit_pages(models, sitemap_urls)
    generate_hardware_hubs(models, sitemap_urls)
    generate_comparison_pages(pairs, sitemap_urls)
    generate_category_and_paper_pages(data, sitemap_urls)
    generate_trust_and_monetization_pages(data, sitemap_urls)
    write_sitemap_and_robots(sitemap_urls)

    print(
        f"[SEO BUILD COMPLETE] Generated {len(sitemap_urls)} static SEO pages under {SITE_DIR}/ "
        f"(1 home + {len(models)} models + {len(models)*len(DEVICES)} hardware-fit + {len(DEVICES)+1} hardware hubs + "
        f"{len(pairs)+1} comparisons + {len(CATEGORY_SLUGS)} categories + 1 papers + 4 trust/monetization) + "
        f"sitemap.xml + robots.txt + ads.txt + _headers."
    )


if __name__ == "__main__":
    main()

