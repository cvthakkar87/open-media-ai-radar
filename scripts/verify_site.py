#!/usr/bin/env python3
"""
Post-build Quality Gate, Run Reporter & Exception-Only Alert Evaluator

Runs after scripts/generate_seo_site.py and BEFORE any commit/deploy:
  1. Verifies 0 broken internal links across all generated HTML pages.
  2. Verifies key pages exist, are non-empty, and contain valid JSON-LD/meta/H1.
  3. Verifies every model page has official upstream source links, Official LICENSE link, and "Checked: YYYY-MM-DD".
  4. Verifies zero Needs Review / non-commercial models leak into data-comm="commercial_safe".
  5. Verifies zero noindex URLs appear in sitemap.xml and zero unverified claims/placeholders exist.
  6. Writes concise reports to data/reports/latest_report.md and data/reports/run-YYYY-MM-DD.json.
  7. Evaluates exception-only alert triggers (license verdict changed, build/verify failed,
     data source stopped responding, or traffic/revenue milestone crossed) and writes
     data/reports/latest_alert.json + GITHUB_OUTPUT.

Exits non-zero on ANY hard verification failure so CI blocks commit & deploy.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA_JSON = ROOT / "data" / "radar_data.json"
REPORTS_DIR = ROOT / "data" / "reports"
RUN_META_PATH = REPORTS_DIR / "latest_run_meta.json"
MONETIZATION_PATH = ROOT / "monetization.json"

FORBIDDEN_STRINGS = (
    "1,000,000+ annual users",
    "run ad blockers at 40%+",
    "YOUR_AFFILIATE_ID",
    "YOUR_AMAZON_TAG",
    "YOUR_STRIPE_PAYMENT_LINK",
)

KEY_FILES = [
    "index.html",
    "hardware/index.html",
    "sponsor/index.html",
    "about/index.html",
    "privacy/index.html",
    "contact/index.html",
    "papers/index.html",
    "sitemap.xml",
    "robots.txt",
    "ads.txt",
    "_headers",
    "assets/styles.css",
    "favicon.ico",
    "favicon.svg",
    "favicon-48x48.png",
    "favicon-96x96.png",
    "apple-touch-icon.png",
    "site.webmanifest",
    "assets/logo-192.png",
    "assets/logo-512.png",
]


def write_github_output(kv: dict[str, str]) -> None:
    out_file = os.getenv("GITHUB_OUTPUT")
    if not out_file:
        return
    with Path(out_file).open("a", encoding="utf-8") as fh:
        for k, v in kv.items():
            fh.write(f"{k}={v}\n")


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    today_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    mon = json.loads(MONETIZATION_PATH.read_text(encoding="utf-8")) if MONETIZATION_PATH.exists() else {}
    site_url = (os.getenv("SITE_URL") or mon.get("site_url") or "https://voicevideoradar.com").rstrip("/")

    hard_errors: list[str] = []
    broken_links: list[dict[str, str]] = []
    missing_source_pages: list[str] = []
    jsonld_errors: list[str] = []
    h1_errors: list[str] = []
    meta_errors: list[str] = []
    noindex_in_sitemap: list[str] = []
    forbidden_hits: list[str] = []

    # 1. Check key files
    for req in KEY_FILES:
        p = SITE / req
        if not p.exists() or p.stat().st_size == 0:
            hard_errors.append(f"Missing or empty key file: site/{req}")

    if not DATA_JSON.exists():
        hard_errors.append("Missing data/radar_data.json")
        data: dict[str, Any] = {"models": [], "stats": {}, "data_source_health": {}}
    else:
        data = json.loads(DATA_JSON.read_text(encoding="utf-8"))

    models = data.get("models") or []
    if not models:
        hard_errors.append("Catalog has 0 models in data/radar_data.json")

    # 2. Parse sitemap.xml
    sitemap_urls: list[str] = []
    if (SITE / "sitemap.xml").exists():
        try:
            ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            sitemap_urls = [
                el.text
                for el in ET.parse(SITE / "sitemap.xml").findall("sm:url/sm:loc", ns)
                if el.text
            ]
        except Exception as exc:
            hard_errors.append(f"Invalid sitemap.xml: {exc}")
    sitemap_set = set(sitemap_urls)

    # 3. Scan every HTML file
    html_files = sorted(SITE.rglob("*.html")) if SITE.exists() else []
    href_re = re.compile(r'<a\s+([^>]*?)href="([^"]+)"([^>]*?)>', re.I)
    ld_re = re.compile(r'<script\s+type="application/ld\+json">(.*?)</script>', re.S | re.I)
    h1_re = re.compile(r"<h1\b[^>]*>.*?</h1>", re.S | re.I)
    title_re = re.compile(r"<title>([^<]+)</title>", re.I)
    desc_re = re.compile(r'<meta\s+name="description"\s+content="([^"]+)"', re.I)
    canon_re = re.compile(r'<link\s+rel="canonical"\s+href="([^"]+)"', re.I)
    checked_re = re.compile(r"Checked:\s*\d{4}-\d{2}-\d{2}")

    indexed_count = 0
    noindex_count = 0

    for f in html_files:
        txt = f.read_text(encoding="utf-8")
        rel = "/" + str(f.relative_to(SITE))
        url_path = "/" if rel == "/index.html" else rel.replace("/index.html", "/")
        full_url = f"{site_url}{url_path}"

        is_noindex = 'content="noindex, follow"' in txt
        if is_noindex:
            noindex_count += 1
            if full_url in sitemap_set:
                noindex_in_sitemap.append(url_path)
        else:
            indexed_count += 1

        if len(h1_re.findall(txt)) != 1:
            h1_errors.append(rel)
        if not title_re.search(txt) or not desc_re.search(txt) or not canon_re.search(txt):
            meta_errors.append(rel)

        for block in ld_re.findall(txt):
            try:
                json.loads(block)
            except Exception as exc:
                jsonld_errors.append(f"{rel}: {exc}")

        for bad in FORBIDDEN_STRINGS:
            if bad in txt:
                forbidden_hits.append(f"{rel} contains '{bad}'")

        # Model page strict source & license checks
        if url_path.startswith("/models/"):
            has_upstream = ("https://huggingface.co/" in txt) or ("https://github.com/" in txt)
            has_lic_link = "Official LICENSE" in txt
            has_checked = bool(checked_re.search(txt))
            if not (has_upstream and has_lic_link and has_checked):
                missing_source_pages.append(url_path)

        # Internal link check
        for _, href, _ in href_re.findall(txt):
            if href.startswith(("http://", "https://", "mailto:", "#", "javascript:")):
                continue
            resolved = urlparse(urljoin(f"{site_url}{rel}", href)).path
            target = SITE / resolved.lstrip("/")
            if resolved.endswith("/"):
                target = target / "index.html"
            if not target.exists():
                broken_links.append({"page": rel, "href": href})

    # 4. Verify Needs Review / non-commercial models never leak into commercial_safe
    unsafe_leaks: list[str] = []
    for m in models:
        if m.get("commercial_status") == "commercial_safe":
            if not m.get("license_source_url") or not m.get("license_checked_at"):
                unsafe_leaks.append(f"{m['slug']} missing license_source_url or license_checked_at")
            if (m.get("geo_restrictions") or "None").strip().lower() not in ("none", ""):
                unsafe_leaks.append(f"{m['slug']} has geo_restrictions but marked commercial_safe")

    # 4b. Verify license category counts sum exactly to total model families (data + rendered homepage)
    breakdown_errors: list[str] = []
    known_statuses = {
        "commercial_safe",
        "geo_or_revenue_cap",
        "needs_review",
        "split_non_commercial",
        "archived_non_commercial",
    }
    unrecognized_statuses = [
        f"{m.get('slug')}:{m.get('commercial_status')}"
        for m in models
        if m.get("commercial_status") not in known_statuses
    ]
    if unrecognized_statuses:
        breakdown_errors.append(f"Unrecognized commercial_status values: {', '.join(unrecognized_statuses[:5])}")

    data_safe = sum(1 for m in models if m.get("commercial_status") == "commercial_safe")
    data_cond = sum(1 for m in models if m.get("commercial_status") == "geo_or_revenue_cap")
    data_nr = sum(1 for m in models if m.get("commercial_status") == "needs_review")
    data_nc = sum(
        1 for m in models if m.get("commercial_status") in ("split_non_commercial", "archived_non_commercial")
    )
    data_sum = data_safe + data_cond + data_nr + data_nc
    if data_sum != len(models):
        breakdown_errors.append(f"Data category counts sum to {data_sum} != total families {len(models)}")

    stats = data.get("stats") or {}
    stats_total = int(stats.get("total_models", -1))
    stats_sum = (
        int(stats.get("commercial_safe_count", 0))
        + int(stats.get("geo_or_rev_cap_count", 0))
        + int(stats.get("needs_review_count", 0))
        + int(stats.get("non_commercial_trap_count", 0))
    )
    if stats_total != len(models) or stats_sum != stats_total:
        breakdown_errors.append(
            f"stats breakdown mismatch: sum={stats_sum}, stats.total_models={stats_total}, len(models)={len(models)}"
        )

    index_path = SITE / "index.html"
    if index_path.exists():
        index_html = index_path.read_text(encoding="utf-8")
        m_sub = re.search(r'<div[^>]*data-license-counts="true"[^>]*>(.*?)</div>', index_html, re.S | re.I)
        if not m_sub:
            breakdown_errors.append("Homepage missing data-license-counts breakdown element")
        else:
            rendered_sub = m_sub.group(1)
            rendered_nums = [int(n) for n in re.findall(r"(\d+)\s+[A-Za-z]", rendered_sub)]
            if not rendered_nums or sum(rendered_nums) != len(models):
                breakdown_errors.append(
                    f"Homepage license breakdown '{rendered_sub.strip()}' sums to {sum(rendered_nums)} != {len(models)} total families"
                )
            expected_rendered = [data_safe, data_cond, data_nr, data_nc]
            if rendered_nums[:4] != expected_rendered:
                breakdown_errors.append(
                    f"Homepage breakdown counts {rendered_nums} != expected [safe={data_safe}, cond={data_cond}, nr={data_nr}, nc={data_nc}]"
                )

    # 4c. Comparison Guide Gates (sitemap, indexability, commercial-safe picks, source links, verified date)
    required_guides = [
        ("best-open-source-elevenlabs-alternatives", ["Voice Cloning", "Text-to-Speech"]),
        ("commercial-safe-local-video-models", ["Video Generation"]),
        ("best-open-source-deepgram-alternatives", ["Speech-to-Text"]),
    ]
    models_by_slug = {m["slug"]: m for m in models}
    guide_errors: list[str] = []

    for g_slug, g_cats in required_guides:
        g_file = SITE / "guides" / g_slug / "index.html"
        g_url = f"{site_url}/guides/{g_slug}/"
        if not g_file.exists() or g_file.stat().st_size == 0:
            guide_errors.append(f"Missing or empty comparison guide: site/guides/{g_slug}/index.html")
            continue

        g_html = g_file.read_text(encoding="utf-8")
        if g_url not in sitemap_set:
            guide_errors.append(f"Guide missing from sitemap.xml: {g_url}")
        if 'content="noindex' in g_html.lower():
            guide_errors.append(f"Guide must be indexable but has noindex tag: /guides/{g_slug}/")
        if f'<link rel="canonical" href="{g_url}" />' not in g_html:
            guide_errors.append(f"Guide missing canonical URL {g_url}")
        if g_html.count("data-beehiiv-form=") > 1:
            guide_errors.append(f"Guide duplicates beehiiv embed script (>1 instance): /guides/{g_slug}/")

        # Verify every commercial-safe pick is genuinely commercial_safe in radar_data.json
        safe_pick_slugs = re.findall(
            r'data-commercial-safe-pick="true"[^>]*data-pick-slug="([^"]+)"', g_html, re.I
        )
        cat_models = [m for m in models if m.get("category") in g_cats]
        cat_safe = [m for m in cat_models if m.get("commercial_status") == "commercial_safe"]
        if cat_safe and not safe_pick_slugs:
            guide_errors.append(f"Guide /guides/{g_slug}/ has 0 commercial-safe picks despite {len(cat_safe)} safe models in data")
        for p_slug in safe_pick_slugs:
            pm = models_by_slug.get(p_slug)
            if not pm:
                guide_errors.append(f"Guide /guides/{g_slug}/ commercial-safe pick '{p_slug}' not found in radar_data.json")
            elif pm.get("commercial_status") != "commercial_safe":
                guide_errors.append(
                    f"Guide /guides/{g_slug}/ lists '{p_slug}' as commercial-safe pick, but current verdict is '{pm.get('commercial_status')}'"
                )

        # Verify featured model cards contain official LICENSE links and Checked dates
        featured_cards = re.findall(
            r'<article[^>]*data-guide-model-slug="([^"]+)"[^>]*>(.*?)</article>', g_html, re.S | re.I
        )
        if len(featured_cards) < 5 or len(featured_cards) > 8:
            guide_errors.append(f"Guide /guides/{g_slug}/ has {len(featured_cards)} featured model cards (expected 5-8)")
        for card_slug, card_body in featured_cards:
            if "Official LICENSE" not in card_body or not checked_re.search(card_body):
                guide_errors.append(
                    f"Guide /guides/{g_slug}/ card '{card_slug}' missing Official LICENSE link or Checked date"
                )

        # Verify last-verified date comes from underlying license_checked_at and is NEVER newer than data
        underlying_dates = sorted(
            {
                str(m.get("license_checked_at"))
                for m in cat_models
                if m.get("license_checked_at") and re.match(r"^\d{4}-\d{2}-\d{2}$", str(m.get("license_checked_at")))
            }
        )
        max_data_date = underlying_dates[-1] if underlying_dates else None
        m_ver_date = re.search(r'data-license-verified-date="([^"]+)"', g_html, re.I)
        if not m_ver_date:
            guide_errors.append(f"Guide /guides/{g_slug}/ missing data-license-verified-date attribute")
        else:
            shown_date = m_ver_date.group(1)
            if max_data_date and re.match(r"^\d{4}-\d{2}-\d{2}$", shown_date) and shown_date > max_data_date:
                guide_errors.append(
                    f"Guide /guides/{g_slug}/ verified date {shown_date} is newer than underlying license_checked_at max {max_data_date}"
                )
        if max_data_date:
            for d_str in re.findall(r"Checked:\s*(\d{4}-\d{2}-\d{2})", g_html):
                if d_str > max_data_date:
                    guide_errors.append(
                        f"Guide /guides/{g_slug}/ contains Checked: {d_str} newer than underlying license_checked_at max {max_data_date}"
                    )

    # 4d. Merged Variant 301 Redirects Gate (site/_redirects)
    redirect_errors: list[str] = []
    merged_pairs: list[tuple[str, str]] = []
    seen_variant_slugs: set[str] = set()
    for m in models:
        p_slug = m["slug"]
        for v in m.get("variants") or []:
            v_slug = (v.get("slug") or "").strip()
            if not v_slug or v_slug == p_slug or v_slug in seen_variant_slugs:
                continue
            if (SITE / "models" / v_slug / "index.html").exists():
                continue
            seen_variant_slugs.add(v_slug)
            merged_pairs.append((v_slug, p_slug))

    if merged_pairs:
        redirects_path = SITE / "_redirects"
        if not redirects_path.exists() or redirects_path.stat().st_size == 0:
            redirect_errors.append("Missing or empty site/_redirects for merged model variants")
        else:
            redirect_lines = {
                line.strip()
                for line in redirects_path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            }
            for v_slug, p_slug in merged_pairs:
                expected_rule = f"/models/{v_slug}/ /models/{p_slug}/ 301"
                if expected_rule not in redirect_lines:
                    redirect_errors.append(f"Missing 301 redirect rule in site/_redirects: {expected_rule}")
                if not (SITE / "models" / p_slug / "index.html").exists():
                    redirect_errors.append(
                        f"Redirect target does not exist for variant '{v_slug}': site/models/{p_slug}/index.html"
                    )

    # 4e. Cloud API Pricing & Deprecation Radar Pages Gate (16 net-new indexed URLs)
    api_radar_errors: list[str] = []
    api_radar_urls = [
        "/api-pricing/video/",
        "/api-pricing/voice/",
        "/deprecations/",
        "/calculators/local-vs-api/",
        "/api-pricing/kling/",
        "/api-pricing/veo/",
        "/api-pricing/seedance/",
        "/api-pricing/wan-video/",
        "/api-pricing/runway-gen-4/",
        "/api-pricing/elevenlabs/",
        "/compare/elevenlabs-vs-deepgram-vs-cartesia/",
        "/compare/fal-vs-replicate-video-pricing/",
        "/compare/kling-vs-veo-vs-runway-pricing/",
        "/alternatives/suno-open-source-commercial/",
        "/hardware/rtx-3060-12gb/",
        "/licenses/commercial-safe-ai-audio-video/",
    ]
    for rel_u in api_radar_urls:
        fp = SITE / rel_u.strip("/") / "index.html"
        full_u = f"{site_url}{rel_u}"
        if not fp.exists() or fp.stat().st_size == 0:
            api_radar_errors.append(f"Missing or empty API Radar page: site{rel_u}index.html")
            continue
        p_html = fp.read_text(encoding="utf-8")
        if full_u not in sitemap_set:
            api_radar_errors.append(f"API Radar page missing from sitemap.xml: {full_u}")
        if 'content="noindex' in p_html.lower():
            api_radar_errors.append(f"API Radar page must be indexable but has noindex: {rel_u}")
        if f'<link rel="canonical" href="{full_u}" />' not in p_html:
            api_radar_errors.append(f"API Radar page missing canonical URL: {full_u}")
        if '"@type": "Dataset"' not in p_html or '"@type": "FAQPage"' not in p_html:
            api_radar_errors.append(f"API Radar page missing Dataset or FAQPage JSON-LD: {rel_u}")
        if p_html.count("data-beehiiv-form=") > 1:
            api_radar_errors.append(f"API Radar page duplicates beehiiv embed (>1): {rel_u}")
    if (SITE / "gpu").exists():
        api_radar_errors.append("Deprecated site/gpu/ directory still exists; GPU pages must live under /hardware/.")
    voice_fp = SITE / "api-pricing" / "voice" / "index.html"
    if voice_fp.exists():
        v_html = voice_fp.read_text(encoding="utf-8")
        if 'id="voice-tts-tbody"' not in v_html or 'id="voice-stt-tbody"' not in v_html:
            api_radar_errors.append("/api-pricing/voice/ must separate TTS (voice-tts-tbody) and STT (voice-stt-tbody) tables.")
    feed_fp = SITE / "feed" / "changes.xml"
    if not feed_fp.exists() or feed_fp.stat().st_size == 0:
        api_radar_errors.append("Missing or empty RSS changelog: site/feed/changes.xml")
    else:
        try:
            feed_root = ET.parse(feed_fp).getroot()
            channel = feed_root.find("channel")
            if feed_root.tag != "rss" or channel is None:
                api_radar_errors.append("Invalid RSS structure in site/feed/changes.xml (expected <rss><channel>)")
            elif channel.find("title") is None or channel.find("link") is None:
                api_radar_errors.append("site/feed/changes.xml missing required <title> or <link> inside <channel>")
        except Exception as exc:
            api_radar_errors.append(f"Invalid XML in site/feed/changes.xml: {exc}")

    expected_csvs = [
        "video-api-pricing.csv",
        "voice-api-pricing.csv",
        "api-deprecations.csv",
        "commercial-safe-local-models.csv",
    ]
    for csv_name in expected_csvs:
        cfp = SITE / "downloads" / csv_name
        if not cfp.exists() or cfp.stat().st_size == 0:
            api_radar_errors.append(f"Missing or empty CSV download: site/downloads/{csv_name}")
            continue
        try:
            with cfp.open("r", encoding="utf-8", newline="") as fh:
                parsed_rows = list(csv.reader(fh))
            if len(parsed_rows) < 2 or not parsed_rows[0]:
                api_radar_errors.append(f"CSV download missing header or data rows: site/downloads/{csv_name}")
        except Exception as exc:
            api_radar_errors.append(f"Failed parsing CSV download site/downloads/{csv_name}: {exc}")

    datadownload_pages = {
        "/api-pricing/video/": ["/downloads/video-api-pricing.csv"],
        "/api-pricing/voice/": ["/downloads/voice-api-pricing.csv"],
        "/deprecations/": ["/downloads/api-deprecations.csv"],
        "/calculators/local-vs-api/": ["/downloads/video-api-pricing.csv", "/downloads/voice-api-pricing.csv"],
        "/licenses/commercial-safe-ai-audio-video/": ["/downloads/commercial-safe-local-models.csv"],
    }
    for rel_u, exp_paths in datadownload_pages.items():
        fp = SITE / rel_u.strip("/") / "index.html"
        if not fp.exists():
            continue
        p_html = fp.read_text(encoding="utf-8")
        if 'download="' not in p_html:
            api_radar_errors.append(f"Page missing download= button attribute: {rel_u}")
        found_ds = None
        for raw_ld in ld_re.findall(p_html):
            try:
                obj = json.loads(raw_ld)
            except Exception:
                continue
            if isinstance(obj, dict) and obj.get("@type") == "Dataset":
                found_ds = obj
                break
        if not found_ds:
            api_radar_errors.append(f"Page missing Dataset JSON-LD: {rel_u}")
            continue
        if found_ds.get("isAccessibleForFree") is not True:
            api_radar_errors.append(f"Dataset JSON-LD missing isAccessibleForFree=true: {rel_u}")
        if found_ds.get("url") != f"{site_url}{rel_u}":
            api_radar_errors.append(f"Dataset JSON-LD url mismatch on {rel_u}: {found_ds.get('url')}")
        dist = found_ds.get("distribution")
        exp_urls = [f"{site_url}{p}" for p in exp_paths]
        if len(exp_paths) == 1:
            if not (
                isinstance(dist, dict)
                and dist.get("@type") == "DataDownload"
                and dist.get("encodingFormat") == "text/csv"
                and dist.get("contentUrl") == exp_urls[0]
            ):
                api_radar_errors.append(f"Dataset DataDownload mismatch on {rel_u}: {dist}")
        else:
            if not (
                isinstance(dist, list)
                and len(dist) == len(exp_paths)
                and all(
                    isinstance(d, dict)
                    and d.get("@type") == "DataDownload"
                    and d.get("encodingFormat") == "text/csv"
                    and d.get("contentUrl") == exp_urls[idx]
                    for idx, d in enumerate(dist)
                )
            ):
                api_radar_errors.append(f"Dataset DataDownload array mismatch on {rel_u}: {dist}")

    if broken_links:
        hard_errors.append(f"Found {len(broken_links)} broken internal links")
    if missing_source_pages:
        hard_errors.append(f"{len(missing_source_pages)} model pages missing source link, LICENSE link, or Checked date")
    if jsonld_errors:
        hard_errors.append(f"{len(jsonld_errors)} JSON-LD parse errors")
    if h1_errors:
        hard_errors.append(f"{len(h1_errors)} pages with invalid H1 count")
    if meta_errors:
        hard_errors.append(f"{len(meta_errors)} pages missing title/description/canonical")
    if noindex_in_sitemap:
        hard_errors.append(f"{len(noindex_in_sitemap)} noindex pages present inside sitemap.xml")
    if forbidden_hits:
        hard_errors.append(f"{len(forbidden_hits)} forbidden unverified claims/placeholders found")
    if unsafe_leaks:
        hard_errors.append(f"{len(unsafe_leaks)} unsafe license leaks: {', '.join(unsafe_leaks[:5])}")
    if breakdown_errors:
        hard_errors.extend(breakdown_errors)
    if guide_errors:
        hard_errors.extend(guide_errors)
    if redirect_errors:
        hard_errors.extend(redirect_errors)
    if api_radar_errors:
        hard_errors.extend(api_radar_errors)

    # 5. Load pipeline run metadata & evaluate exception-only alert triggers
    run_meta: dict[str, Any] = {}
    if RUN_META_PATH.exists():
        run_meta = json.loads(RUN_META_PATH.read_text(encoding="utf-8"))

    events = run_meta.get("new_events") or []
    models_added = [e for e in events if e.get("event_type") == "model_added"]
    license_changes = [
        e for e in events if e.get("event_type") in ("commercial_status_changed", "weights_license_changed")
    ]
    other_changes = [
        e for e in events if e.get("event_type") not in ("model_added", "commercial_status_changed", "weights_license_changed")
    ]
    needs_review = run_meta.get("needs_review_models") or [
        {
            "slug": m["slug"],
            "name": m["name"],
            "code_license": m.get("code_license"),
            "weights_license": m.get("weights_license"),
            "license_source_url": m.get("license_source_url"),
        }
        for m in models
        if m.get("commercial_status") == "needs_review"
    ]
    source_health = run_meta.get("data_source_health") or data.get("data_source_health") or {}

    alert_reasons: list[str] = []
    if hard_errors:
        alert_reasons.append(f"Build/verification failed ({len(hard_errors)} hard errors)")
    if license_changes:
        alert_reasons.append(f"{len(license_changes)} license verdict(s) changed")
    degraded_sources = [
        name
        for key, name in (("github_ok", "GitHub API"), ("huggingface_ok", "Hugging Face API"), ("arxiv_ok", "arXiv API"))
        if source_health and source_health.get(key) is False
    ]
    if degraded_sources:
        alert_reasons.append(f"Data source(s) stopped responding: {', '.join(degraded_sources)}")

    # Optional traffic/revenue milestone check (only triggers when live analytics env vars are connected)
    milestone_status = "Not connected yet (TODO: add Cloudflare Analytics / Vast.ai API token to evaluate)"
    cur_visits = os.getenv("MONTHLY_VISITS")
    cur_rev = os.getenv("MONTHLY_REVENUE_USD")
    milestones = mon.get("milestones") or {}
    if cur_visits and cur_visits.isdigit():
        thresh_v = int(milestones.get("monthly_visits_alert", 10000))
        if int(cur_visits) >= thresh_v:
            alert_reasons.append(f"Traffic milestone crossed: {int(cur_visits):,} monthly visits (>= {thresh_v:,})")
        milestone_status = f"Checked ({int(cur_visits):,} monthly visits vs {thresh_v:,} threshold)"
    if cur_rev:
        try:
            rev_val = float(cur_rev)
            thresh_r = float(milestones.get("monthly_revenue_usd_alert", 100))
            if rev_val >= thresh_r:
                alert_reasons.append(f"Revenue milestone crossed: ${rev_val:,.2f}/mo (>= ${thresh_r:,.2f})")
            milestone_status += f" · ${rev_val:,.2f}/mo revenue"
        except ValueError:
            pass

    alert_triggered = bool(alert_reasons)

    # 6. Write concise daily report (Markdown + JSON)
    report_json = {
        "date": today_iso,
        "run_id": run_meta.get("run_id") or data.get("meta", {}).get("run_id"),
        "verification_passed": len(hard_errors) == 0,
        "hard_errors": hard_errors,
        "pages_published": {
            "total_html": len(html_files),
            "indexed_sitemap": len(sitemap_urls),
            "noindex_long_tail": noindex_count,
        },
        "models_summary": {
            "canonical_families": len(models),
            "merged_variants": data.get("stats", {}).get("merged_variants_count", 0),
            "commercial_safe": data_safe,
            "conditional_capped": data_cond,
            "needs_review": data_nr,
            "non_commercial_traps": data_nc,
        },
        "models_added": models_added,
        "license_verdicts_changed": license_changes,
        "other_changes": other_changes,
        "broken_links_count": len(broken_links),
        "broken_links_sample": broken_links[:10],
        "missing_source_pages": missing_source_pages,
        "needs_review_models": needs_review,
        "data_source_health": source_health,
        "milestone_status": milestone_status,
        "alert_triggered": alert_triggered,
        "alert_reasons": alert_reasons,
    }

    (REPORTS_DIR / f"run-{today_iso}.json").write_text(json.dumps(report_json, indent=2), encoding="utf-8")
    (REPORTS_DIR / "latest_alert.json").write_text(
        json.dumps({"date": today_iso, "alert_triggered": alert_triggered, "alert_reasons": alert_reasons}, indent=2),
        encoding="utf-8",
    )

    api_radar_meta_path = ROOT / "data" / "api_radar" / "api_models.json"
    api_radar_summary = "Not synced yet"
    if api_radar_meta_path.exists():
        try:
            am = json.loads(api_radar_meta_path.read_text(encoding="utf-8"))
            am_meta = am.get("meta") or {}
            t2_chg = am_meta.get("tier2_changed_providers") or []
            api_radar_summary = (
                f"{len(am.get('models') or [])} API models · "
                f"{am_meta.get('price_changes_detected', 0)} price change(s) · "
                f"Tier2 changed={','.join(t2_chg) if t2_chg else 'none'}"
            )
        except Exception:
            api_radar_summary = "Metadata parse error"

    md_lines = [
        f"# VoiceVideoRadar Automated Run Report — {today_iso}",
        "",
        f"- **Verification Status:** {'PASSED' if not hard_errors else 'FAILED (deploy blocked)'}",
        f"- **Alert Status:** {'ALERT TRIGGERED — ' + '; '.join(alert_reasons) if alert_triggered else 'Silent (no exceptions)'}",
        f"- **Pages Published:** {len(html_files)} total HTML ({len(sitemap_urls)} indexed in `sitemap.xml`, {noindex_count} `noindex, follow` long-tail)",
        f"- **Model Families:** {len(models)} canonical families ({data.get('stats', {}).get('merged_variants_count', 0)} near-duplicate variants grouped inside pages)",
        f"- **License Breakdown ({data_sum}/{len(models)}):** {data_safe} Commercial-Safe · {data_cond} Conditional/Capped · {data_nr} Needs Review · {data_nc} NC traps",
        f"- **Cloud API Radar:** {api_radar_summary}",
        f"- **Broken Internal Links Found:** {len(broken_links)}",
        f"- **Models Added Today:** {len(models_added)}",
        f"- **License Verdicts Changed Today:** {len(license_changes)}",
        f"- **Flagged `Needs Review`:** {len(needs_review)} (excluded from Commercial-Safe filter)",
        f"- **Data Sources:** GitHub={'OK' if source_health.get('github_ok', True) else 'DOWN'} · Hugging Face={'OK' if source_health.get('huggingface_ok', True) else 'DOWN'} · arXiv={'OK' if source_health.get('arxiv_ok', True) else 'DOWN'}",
        f"- **Traffic/Revenue Milestones:** {milestone_status}",
        "",
    ]

    if hard_errors:
        md_lines.append("## Hard Verification Errors (Deploy Blocked)")
        for err in hard_errors:
            md_lines.append(f"- {err}")
        md_lines.append("")

    if license_changes:
        md_lines.append("## License Verdicts Changed")
        for ev in license_changes:
            md_lines.append(
                f"- **{ev.get('name', ev.get('slug'))}** (`{ev.get('event_type')}`): `{ev.get('old_value')}` -> `{ev.get('new_value')}` ([source]({ev.get('license_source_url') or ''}))"
            )
        md_lines.append("")

    if models_added:
        md_lines.append("## Models Added")
        for ev in models_added:
            md_lines.append(
                f"- **{ev.get('name', ev.get('slug'))}** ({ev.get('category')}) — `{ev.get('commercial_status')}`"
            )
        md_lines.append("")

    if needs_review:
        md_lines.append("## Models Flagged `Needs Review`")
        for nr in needs_review:
            md_lines.append(
                f"- **{nr['name']}** (`{nr.get('code_license')}` / `{nr.get('weights_license')}`) — [Official Source]({nr.get('license_source_url') or ''})"
            )
        md_lines.append("")

    (REPORTS_DIR / "latest_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    write_github_output(
        {
            "alert_triggered": "true" if alert_triggered else "false",
            "alert_summary": "; ".join(alert_reasons) if alert_reasons else "none",
            "verification_passed": "true" if not hard_errors else "false",
        }
    )

    print(
        f"[VERIFY] Status={'PASSED' if not hard_errors else 'FAILED'} | "
        f"HTML={len(html_files)} | Sitemap={len(sitemap_urls)} | BrokenLinks={len(broken_links)} | "
        f"LicenseChanges={len(license_changes)} | NeedsReview={len(needs_review)} | "
        f"Alert={'YES (' + '; '.join(alert_reasons) + ')' if alert_triggered else 'SILENT'}"
    )
    if hard_errors:
        for e in hard_errors:
            print(f"  [ERROR] {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
