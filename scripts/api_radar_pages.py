#!/usr/bin/env python3
"""
Cloud API Pricing & Deprecation Radar — 16 Net-New Indexed Programmatic SEO Pages

Generates:
  Cluster A (4): /api-pricing/video/, /api-pricing/voice/, /deprecations/, /calculators/local-vs-api/
  Cluster B (6): /api-pricing/kling/, /api-pricing/veo/, /api-pricing/seedance/,
                 /api-pricing/wan-video/, /api-pricing/runway-gen-4/, /api-pricing/elevenlabs/
  Cluster C (4): /compare/elevenlabs-vs-deepgram-vs-cartesia/, /compare/fal-vs-replicate-video-pricing/,
                 /compare/kling-vs-veo-vs-runway-pricing/, /alternatives/suno-open-source-commercial/
  Cluster D (2): /hardware/rtx-3060-12gb/, /licenses/commercial-safe-ai-audio-video/

Every page is pure server-rendered static HTML with:
  - Unique <title> (<= 60 chars) & <meta name="description"> (<= 155 chars)
  - Canonical https://voicevideoradar.com/...
  - Dataset + FAQPage JSON-LD (3 concise Q&As)
  - Responsive stacked-card tables (zero mobile horizontal scroll)
  - Single inline beehiiv alert box (#newsletter) + footer "Subscribe above" anchor
"""

from __future__ import annotations

import datetime as dt
from email.utils import format_datetime
import html
import json
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

API_RADAR_NEW_URLS = [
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

ALERT_HEADLINE = "Get alerted on price drops, hikes & API deprecations."
ALERT_SUBCOPY = (
    "Get alerted if pricing changes, a cheaper host drops (15%+ savings), or an endpoint is deprecated. "
    "Delivered via VoiceVideoRadar Weekly (beehiiv); unsubscribe in any email."
)


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _usd(val: float | int | None, digits: int = 2) -> str:
    if val is None or val <= 0:
        return "Not verified yet"
    return f"${float(val):,.{digits}f}"


def _raw_rate_label(r: dict[str, Any]) -> str:
    p = float(r.get("raw_price_usd") or 0)
    u = r.get("raw_unit") or ""
    if u == "per_second":
        return f"${p:.4f}/sec".rstrip("0").rstrip(".") if p < 0.01 else f"${p:.3f}/sec".rstrip("0").rstrip(".")
    if u == "per_credit_sec":
        credits = round(p / 0.01, 1)
        return f"{credits:g} cr/sec (${p:.2f}/s)"
    if u == "per_char":
        return f"${p * 1000:.3f}/1K ch"
    if u == "per_1k_chars":
        return f"${p:.3f}/1K ch"
    if u == "per_video_5s":
        return f"${p:.2f}/clip"
    return f"${p:.4f} ({u})"


def _short_date(iso_str: str | None) -> str:
    if not iso_str:
        return "Not verified yet"
    return str(iso_str)[:10]


def _faq_ld(items: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in items
        ],
    }


def _dataset_ld(
    site_url: str,
    rel_path: str,
    name: str,
    description: str,
    last_modified: str,
    csv_paths: list[str] | None = None,
) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": name,
        "description": description,
        "url": f"{site_url}{rel_path}",
        "isAccessibleForFree": True,
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "dateModified": last_modified,
        "creator": {"@type": "Organization", "name": "VoiceVideoRadar", "url": f"{site_url}/"},
    }
    if csv_paths:
        downloads = [
            {
                "@type": "DataDownload",
                "contentUrl": f"{site_url}{p}",
                "encodingFormat": "text/csv",
            }
            for p in csv_paths
        ]
        obj["distribution"] = downloads[0] if len(downloads) == 1 else downloads
    return obj


def _render_faq_html(items: list[tuple[str, str]]) -> str:
    rows = "".join(
        f'<div class="faq-item"><div class="faq-q">{_esc(q)}</div><p class="faq-a">{_esc(a)}</p></div>'
        for q, a in items
    )
    return f'<section style="margin-top:26px;"><h2>Frequently Asked Questions</h2><div class="card">{rows}</div></section>'


def _trap_badges(r: dict[str, Any]) -> str:
    pills = []
    if r.get("credits_expire"):
        pills.append('<span class="badge badge-danger trap-pill">Expiring Credits</span>')
    mm = int(r.get("min_monthly_commitment_usd") or 0)
    if mm > 0:
        pills.append(f'<span class="badge badge-warning trap-pill">Min ${mm}/mo</span>')
    else:
        pills.append('<span class="badge badge-success trap-pill">Pay-As-You-Go</span>')
    if r.get("deprecation_date"):
        pills.append(f'<span class="badge badge-danger trap-pill">Sunset {_esc(r["deprecation_date"])}</span>')
    return " ".join(pills)


CLUSTER_B_SLUGS = {"kling", "veo", "seedance", "wan-video", "runway-gen-4", "elevenlabs"}


def _route_row(r: dict[str, Any], model_name: str, model_slug: str, root_prefix: str, unit_lbl: str, show_model: bool = True) -> str:
    res = r.get("resolution") or "Standard"
    audio = r.get("includes_audio")
    badge_txt = f"{res}" + (" + Audio" if audio is True else (" · Silent" if audio is False else ""))
    if show_model:
        title_html = (
            f'<a href="{_esc(root_prefix)}api-pricing/{_esc(model_slug)}/"><strong>{_esc(model_name)}</strong></a>'
            if model_slug in CLUSTER_B_SLUGS
            else f'<strong>{_esc(model_name)}</strong>'
        )
        model_cell = f'<td>{title_html}<div class="lic-meta">{_esc(r.get("endpoint_id", ""))}</div></td>'
    else:
        model_cell = f'<td><span class="mono" style="font-size:12.5px;">{_esc(r.get("endpoint_id", ""))}</span></td>'
    norm_p = float(r.get("normalized_price_usd") or 0)
    return (
        f'<tr data-provider="{_esc(r["provider_id"])}" data-res="{_esc(res.lower())}" data-payg="{"1" if int(r.get("min_monthly_commitment_usd") or 0) == 0 else "0"}" data-norm="{norm_p:.4f}">'
        f"{model_cell}"
        f'<td data-label="Provider"><strong>{_esc(r.get("provider_label", r["provider_id"]))}</strong><div style="margin-top:4px;"><span class="badge badge-neutral">{_esc(badge_txt)}</span></div></td>'
        f'<td class="mono" data-label="Raw Rate">{_esc(_raw_rate_label(r))}</td>'
        f'<td class="num" data-label="{_esc(unit_lbl)}"><strong>{_usd(norm_p)}</strong><div class="lic-meta">{_esc(unit_lbl)}</div></td>'
        f'<td class="num" data-label="Est. Monthly"><span class="est-monthly mono" data-base="{norm_p:.4f}">{_usd(norm_p * 10)}</span><div class="lic-meta">at <span class="est-vol">10</span>x</div></td>'
        f'<td data-label="Billing Terms">{_trap_badges(r)}</td>'
        f'<td data-label="Verified"><a href="{_esc(r["source_url"])}" target="_blank" rel="noopener">Source &nearr;</a><div class="lic-meta">{_esc(_short_date(r.get("last_verified_at")))}</div></td>'
        f'<td data-label="Alerts"><a class="btn" style="padding:4px 9px;font-size:12px;" href="#newsletter">Track</a></td>'
        f"</tr>"
    )


def _slider_script(tbody_selector: str, default_units: int, unit_name: str, gpu_hourly: float, mins_per_gpu_hr: float) -> str:
    return f"""
    <script>
      (function(){{
        const slider = document.getElementById('usage-slider');
        const label = document.getElementById('usage-label');
        const gpuEst = document.getElementById('usage-gpu-est');
        const provFilter = document.getElementById('filter-provider');
        const paygFilter = document.getElementById('filter-payg');
        const rows = Array.from(document.querySelectorAll('{tbody_selector} tr'));
        if (!slider || rows.length === 0) return;
        function update(){{
          const units = parseInt(slider.value, 10) || {default_units};
          if (label) label.textContent = units.toLocaleString() + ' {unit_name}';
          const gpuHrs = units / {mins_per_gpu_hr};
          if (gpuEst) gpuEst.textContent = '$' + (gpuHrs * {gpu_hourly}).toFixed(2) + '/mo (~' + gpuHrs.toFixed(1) + ' hrs RTX 4090)';
          const pVal = provFilter ? provFilter.value : 'ALL';
          const onlyPayg = paygFilter ? paygFilter.checked : false;
          rows.forEach(r => {{
            const okP = pVal === 'ALL' || r.dataset.provider === pVal;
            const okG = !onlyPayg || r.dataset.payg === '1';
            r.style.display = (okP && okG) ? '' : 'none';
            const cell = r.querySelector('.est-monthly');
            const vol = r.querySelector('.est-vol');
            if (cell) {{
              const base = parseFloat(cell.dataset.base || '0');
              cell.textContent = '$' + (base * units).toLocaleString(undefined, {{minimumFractionDigits:2, maximumFractionDigits:2}});
            }}
            if (vol) vol.textContent = units.toLocaleString();
          }});
        }}
        slider.addEventListener('input', update);
        if (provFilter) provFilter.addEventListener('change', update);
        if (paygFilter) paygFilter.addEventListener('change', update);
        update();
      }})();
    </script>
    """


def _local_alt_card(
    local_m: dict[str, Any] | None,
    root_prefix: str,
    helpers: dict[str, Callable[..., Any]],
) -> str:
    if not local_m:
        return ""
    lbl, cls = helpers["license_badge"](local_m["commercial_status"])
    return f"""
    <section class="card" style="border-color:var(--primary);margin-top:22px;">
      <div class="kpi-label" style="color:var(--primary);">Local Open-Weight Alternative (Zero Per-Minute API Fees)</div>
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:14px;margin-top:8px;">
        <div>
          <h3 style="margin:0 0 4px;"><a href="{_esc(root_prefix)}models/{_esc(local_m['slug'])}/">{_esc(local_m['name'])}</a> <span class="badge {cls}">{_esc(lbl)}</span></h3>
          <div style="font-size:13.5px;color:var(--muted);">
            VRAM Floor: <span class="mono">{_esc(helpers['fmt_vram_pair'](local_m))}</span> &middot;
            Mac RAM: <span class="mono">{_esc(helpers['fmt_mac_ram'](local_m))}</span> &middot;
            License: {_esc(local_m['code_license'])} / {_esc(local_m['weights_license'])}
          </div>
        </div>
        <div class="btn-row" style="margin-top:0;">
          <a class="btn btn-primary" href="{_esc(root_prefix)}models/{_esc(local_m['slug'])}/">View Local Specs &rarr;</a>
          <a class="btn" href="{_esc(root_prefix)}calculators/local-vs-api/">Break-Even Calculator &rarr;</a>
        </div>
      </div>
    </section>
    """


def generate_api_radar_pages(
    local_data: dict[str, Any],
    api_data: dict[str, Any],
    sitemap_urls: list[tuple[Any, ...]],
    helpers: dict[str, Callable[..., Any]],
) -> None:
    site_url = helpers["site_url"]
    render_page = helpers["render_page"]
    write_html = helpers["write_html"]
    render_newsletter_section = helpers["render_newsletter_section"]
    license_badge = helpers["license_badge"]
    render_license_verdict = helpers["render_license_verdict"]
    fmt_vram_pair = helpers["fmt_vram_pair"]
    fmt_mac_ram = helpers["fmt_mac_ram"]
    fmt_num = helpers["fmt_num"]
    editorial_disclosure = helpers["editorial_disclosure"]

    local_models = local_data.get("models") or []
    local_by_slug = {m["slug"]: m for m in local_models}

    api_models = api_data.get("models") or []
    api_by_slug = {m["slug"]: m for m in api_models}
    api_routes = api_data.get("routes") or []
    deprecations = api_data.get("deprecations") or []
    snapshots = api_data.get("snapshots") or []
    gpu_baselines = api_data.get("runpod_gpu_baselines") or []
    api_meta = api_data.get("meta") or {}
    verified_date = _short_date(api_meta.get("generated_at"))

    routes_by_model: dict[str, list[dict[str, Any]]] = {}
    for r in api_routes:
        routes_by_model.setdefault(r["model_slug"], []).append(r)

    def _emit(
        rel_path: str,
        title: str,
        description: str,
        body_html: str,
        breadcrumbs: list[tuple[str, str]],
        faqs: list[tuple[str, str]],
        ds_name: str,
        extra_scripts: str = "",
        priority: str = "0.85",
        csv_paths: list[str] | None = None,
    ) -> None:
        html_doc = render_page(
            rel_path=rel_path,
            title=title[:60],
            description=description[:155],
            body_html=body_html + _render_faq_html(faqs),
            breadcrumbs=breadcrumbs,
            extra_json_ld=[
                _dataset_ld(site_url, rel_path, ds_name, description[:155], verified_date, csv_paths=csv_paths),
                _faq_ld(faqs),
            ],
            extra_scripts=extra_scripts,
            footer_checked_date=verified_date,
        )
        write_html(rel_path.rstrip("/") or "/", html_doc, sitemap_urls, priority=priority, include_in_sitemap=True, lastmod=verified_date)

    # ------------------------------------------------------------------
    # CLUSTER A (4): Hubs & Interactive Tools
    # ------------------------------------------------------------------

    # 1. /api-pricing/video/
    video_models = [m for m in api_models if m["modality"] == "video"]
    video_routes = sorted(
        [r for r in api_routes if r["normalized_unit"] == "usd_per_min_video"],
        key=lambda x: x["normalized_price_usd"],
    )
    video_providers = sorted({r["provider_id"] for r in video_routes})
    v_rows = "".join(
        _route_row(r, api_by_slug[r["model_slug"]]["name"], r["model_slug"], "../../", "USD / min")
        for r in video_routes
        if r["model_slug"] in api_by_slug
    )
    v_spreads = "".join(
        f'<a class="pill-link" href="../{_esc(m["slug"])}/">{_esc(m["family"])}: from {_usd(m["best_price_usd_normalized"])}/min'
        + (f' <span class="spread-pill">{m["price_spread_pct"]:g}% spread ({_esc(m.get("price_spread_label", "same tier"))})</span>' if m["price_spread_pct"] >= 10 else "")
        + "</a>"
        for m in video_models
        if m["slug"] in ("kling", "veo", "seedance", "wan-video", "runway-gen-4")
    )
    video_body = f"""
    <h1>AI Video API Pricing Index (USD / Min)</h1>
    <p class="lead">Normalized live rates per <strong>1 minute of generated video</strong> across fal.ai, Replicate, Google Vertex AI, Runway, ByteDance, and Alibaba. Last synced: <strong>{_esc(verified_date)}</strong>.</p>
    <p class="disclosure-note" style="margin-top:0;">{_esc(editorial_disclosure)}</p>
    <div class="pill-grid" style="margin-bottom:18px;">{v_spreads}</div>

    <div class="card api-slider-box">
      <div class="filter-bar" style="margin-bottom:8px;">
        <div style="flex:1 1 240px;">
          <label for="usage-slider" style="font-size:13px;font-weight:600;">Monthly Video Volume: <span id="usage-label" class="mono">60 min/mo</span></label><br />
          <input id="usage-slider" type="range" min="10" max="1000" step="10" value="60" style="width:100%;max-width:420px;margin-top:6px;" />
        </div>
        <div>
          <select id="filter-provider" aria-label="Filter by provider">
            <option value="ALL">All Providers</option>
            {"".join(f'<option value="{_esc(p)}">{_esc(p)}</option>' for p in video_providers)}
          </select>
        </div>
        <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="filter-payg" type="checkbox" /> Pay-As-You-Go Only
        </label>
      </div>
      <div style="font-size:13px;color:var(--muted);display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;">
        <span>Estimated self-hosted RunPod RTX 4090 baseline: <strong id="usage-gpu-est" class="mono">$0.00/mo</strong> &middot; <a href="../../calculators/local-vs-api/">Open Full Break-Even Calculator &rarr;</a></span>
        <a class="btn" style="padding:5px 11px;font-size:12.5px;" href="../../downloads/video-api-pricing.csv" download="video-api-pricing.csv">Download Live CSV &darr;</a>
      </div>
    </div>

    <div class="table-wrap">
      <table class="responsive-cards">
        <thead>
          <tr><th>Model &amp; Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">USD / min</th><th class="num">Monthly Est.</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr>
        </thead>
        <tbody id="video-tbody">{v_rows}</tbody>
      </table>
    </div>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/api-pricing/video/",
        "AI Video API Pricing Index — USD per Minute Compared",
        "Compare live AI video API pricing normalized to USD per minute across Kling, Veo, Seedance, Wan, Runway, and MiniMax on fal.ai, Replicate, and Vertex.",
        video_body,
        [("Home", "/"), ("Video API Pricing", "/api-pricing/video/")],
        [
            ("How is AI video API pricing normalized here?", "Every endpoint is converted to USD per 1 minute (60 seconds) of generated video output so per-second, credit, and clip-based APIs compare fairly."),
            ("What is the cheapest video API route in this index?", f"The lowest normalized route currently tracked is {video_routes[0]['endpoint_id']} on {video_routes[0]['provider_label']} at {_usd(video_routes[0]['normalized_price_usd'])} per minute."),
            ("When is local or RunPod cheaper than cloud video APIs?", "Once monthly video volume grows past ~100–200 minutes, self-hosting an Apache-2.0 model like Wan 2.2 on a rented RTX 4090 or local 24 GB GPU typically cuts per-minute cost sharply."),
        ],
        "VoiceVideoRadar Video API Pricing Dataset",
        extra_scripts=_slider_script("#video-tbody", 60, "min/mo", 0.59, 6.0),
        priority="0.95",
        csv_paths=["/downloads/video-api-pricing.csv"],
    )

    # 2. /api-pricing/voice/
    voice_routes = sorted(
        [r for r in api_routes if r["normalized_unit"] == "usd_per_10min_voice"],
        key=lambda x: x["normalized_price_usd"],
    )
    tts_routes = [r for r in voice_routes if api_by_slug.get(r["model_slug"], {}).get("modality") == "voice_tts"]
    stt_routes = [r for r in voice_routes if api_by_slug.get(r["model_slug"], {}).get("modality") == "voice_stt"]
    voice_providers = sorted({r["provider_id"] for r in voice_routes})
    tts_rows = "".join(
        _route_row(r, api_by_slug[r["model_slug"]]["name"], r["model_slug"], "../../", "USD / 10 min")
        for r in tts_routes
        if r["model_slug"] in api_by_slug
    )
    stt_rows = "".join(
        _route_row(r, api_by_slug[r["model_slug"]]["name"], r["model_slug"], "../../", "USD / 10 min")
        for r in stt_routes
        if r["model_slug"] in api_by_slug
    )
    voice_body = f"""
    <h1>AI Voice, TTS &amp; STT API Pricing (USD / 10 Min)</h1>
    <p class="lead">Normalized cost per <strong>10 minutes of speech (~9,000 characters TTS / 600s STT)</strong> across ElevenLabs, Deepgram, Cartesia, OpenAI, MiniMax, Together, Groq, and Replicate. Last synced: <strong>{_esc(verified_date)}</strong>.</p>
    <p class="disclosure-note" style="margin-top:0;">{_esc(editorial_disclosure)}</p>
    <div class="pill-grid" style="margin-bottom:18px;">
      <a class="pill-link" href="#tts-pricing">Text-to-Speech (TTS): {len(tts_routes)} routes</a>
      <a class="pill-link" href="#stt-pricing">Speech-to-Text (STT): {len(stt_routes)} routes</a>
      <a class="pill-link" href="../elevenlabs/">ElevenLabs Breakdown</a>
      <a class="pill-link" href="../../compare/elevenlabs-vs-deepgram-vs-cartesia/">ElevenLabs vs Deepgram vs Cartesia</a>
    </div>

    <div class="card api-slider-box">
      <div class="filter-bar" style="margin-bottom:8px;">
        <div style="flex:1 1 240px;">
          <label for="usage-slider" style="font-size:13px;font-weight:600;">Monthly Voice Volume: <span id="usage-label" class="mono">100 x 10-min blocks</span></label><br />
          <input id="usage-slider" type="range" min="10" max="1000" step="10" value="100" style="width:100%;max-width:420px;margin-top:6px;" />
        </div>
        <div>
          <select id="filter-provider" aria-label="Filter by provider">
            <option value="ALL">All Providers</option>
            {"".join(f'<option value="{_esc(p)}">{_esc(p)}</option>' for p in voice_providers)}
          </select>
        </div>
        <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="filter-payg" type="checkbox" /> Pay-As-You-Go Only
        </label>
      </div>
      <div style="font-size:13px;color:var(--muted);display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;">
        <span>Estimated self-hosted RunPod RTX 4090 baseline: <strong id="usage-gpu-est" class="mono">$0.00/mo</strong> &middot; <a href="../../compare/elevenlabs-vs-deepgram-vs-cartesia/">Compare ElevenLabs vs Deepgram vs Cartesia &rarr;</a></span>
        <a class="btn" style="padding:5px 11px;font-size:12.5px;" href="../../downloads/voice-api-pricing.csv" download="voice-api-pricing.csv">Download Live CSV &darr;</a>
      </div>
    </div>

    <section id="tts-pricing">
      <h2>Text-to-Speech (TTS) API Pricing (USD / 10 Min &middot; ~9,000 Chars)</h2>
      <div class="table-wrap">
        <table class="responsive-cards">
          <thead>
            <tr><th>Model &amp; Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">USD / 10 min</th><th class="num">Monthly Est.</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr>
          </thead>
          <tbody id="voice-tts-tbody" class="voice-calc-tbody">{tts_rows}</tbody>
        </table>
      </div>
    </section>

    <section id="stt-pricing" style="margin-top:28px;">
      <h2>Speech-to-Text (STT) API Pricing (USD / 10 Min &middot; 600s Audio)</h2>
      <div class="table-wrap">
        <table class="responsive-cards">
          <thead>
            <tr><th>Model &amp; Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">USD / 10 min</th><th class="num">Monthly Est.</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr>
          </thead>
          <tbody id="voice-stt-tbody" class="voice-calc-tbody">{stt_rows}</tbody>
        </table>
      </div>
    </section>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/api-pricing/voice/",
        "AI Voice, TTS & STT API Pricing — USD per 10 Min",
        "Compare live TTS and STT API pricing normalized per 10 minutes (~9,000 chars) across ElevenLabs, Deepgram, Cartesia, OpenAI, Groq, and open-weight hosts.",
        voice_body,
        [("Home", "/"), ("Voice API Pricing", "/api-pricing/voice/")],
        [
            ("How is voice API pricing normalized?", "TTS rates are converted to USD per 9,000 characters (~10 minutes of natural English speech), and STT rates are scaled to 600 seconds (10 minutes of audio)."),
            ("Which voice APIs have expiring credits or monthly minimums?", "Direct subscription tiers on ElevenLabs, Cartesia, and MiniMax flag expiring monthly credits or minimum monthly plans, while hosts like Together, Replicate, Groq, and Deepgram PAYG allow true pay-as-you-go billing."),
            ("What is the cheapest commercial-safe local TTS replacement?", "Kokoro-82M (Apache-2.0, CPU-ready / 4 GB VRAM) and Chatterbox (MIT, 6 GB VRAM) eliminate per-character fees for self-hosted apps."),
        ],
        "VoiceVideoRadar Voice API Pricing Dataset",
        extra_scripts=_slider_script(".voice-calc-tbody", 100, "x 10-min blocks", 0.59, 60.0),
        priority="0.95",
        csv_paths=["/downloads/voice-api-pricing.csv"],
    )

    # 3. /deprecations/
    upcoming_deps = [d for d in deprecations if d.get("status") == "upcoming"]
    sunset_deps = [d for d in deprecations if d.get("status") == "sunset"]
    dep_rows = []
    for d in deprecations:
        st = d["status"]
        badge_cls = "badge-warning" if st == "upcoming" else "badge-danger"
        still = ", ".join(d.get("still_hosted_on") or [])
        still_html = f'<div class="lic-meta">Still hosted: {_esc(still)}</div>' if still else ""
        rep_slug = d.get("replacement_model_slug") or ""
        if rep_slug in CLUSTER_B_SLUGS:
            rep_html = f'<a href="../api-pricing/{_esc(rep_slug)}/">{_esc(api_by_slug[rep_slug]["name"])}</a>'
        elif rep_slug in local_by_slug:
            rep_html = f'<a href="../models/{_esc(rep_slug)}/">{_esc(local_by_slug[rep_slug]["name"])} (Local)</a>'
        elif rep_slug in api_by_slug:
            rep_hub = "video" if api_by_slug[rep_slug]["modality"] == "video" else "voice"
            rep_html = f'<a href="../api-pricing/{rep_hub}/">{_esc(api_by_slug[rep_slug]["name"])}</a>'
        else:
            rep_html = _esc(rep_slug or "Check provider docs")
        dep_rows.append(
            f'<tr data-status="{_esc(st)}" data-modality="{_esc(d.get("modality", ""))}">'
            f'<td><span class="mono" style="font-size:12.5px;"><strong>{_esc(d["model_name"])}</strong></span><div class="lic-meta">{_esc(d["provider_id"])} &middot; {_esc(d.get("modality", ""))}</div></td>'
            f'<td data-label="Status"><span class="badge {badge_cls}">{_esc("Upcoming" if st == "upcoming" else "Sunset")}</span></td>'
            f'<td class="mono" data-label="Sunset Date">{_esc(d["sunset_date"])}<div class="countdown-badge lic-meta" data-date="{_esc(d["sunset_date"])}"></div></td>'
            f'<td data-label="Replacement">{rep_html}{still_html}</td>'
            f'<td data-label="Source"><a href="{_esc(d["source_url"])}" target="_blank" rel="noopener">Official Notice &nearr;</a></td>'
            f"</tr>"
        )
    dep_script = """
    <script>
      (function(){
        const now = new Date();
        document.querySelectorAll('.countdown-badge').forEach(el => {
          const dt = new Date(el.dataset.date + 'T00:00:00Z');
          const diff = Math.ceil((dt - now) / 86400000);
          el.textContent = diff > 0 ? (diff + ' day' + (diff === 1 ? '' : 's') + ' left') : (Math.abs(diff) + 'd ago');
        });
        const sel = document.getElementById('dep-filter');
        const rows = Array.from(document.querySelectorAll('#dep-tbody tr'));
        if (sel) sel.addEventListener('change', () => {
          rows.forEach(r => {
            r.style.display = (sel.value === 'ALL' || r.dataset.status === sel.value) ? '' : 'none';
          });
        });
      })();
    </script>
    """
    dep_body = f"""
    <h1>Voice &amp; Video AI API Deprecation Tracker</h1>
    <p class="lead">Live sunset dates, countdown timers, and drop-in replacements extracted daily from LiteLLM provider deprecation metadata. Last synced: <strong>{_esc(verified_date)}</strong>.</p>
    <div class="grid grid-3" style="margin-bottom:18px;">
      <div class="card"><div class="kpi-label">Upcoming Retirements</div><div class="kpi-value">{len(upcoming_deps)}</div><div class="kpi-sub">Active countdowns to plan migrations</div></div>
      <div class="card"><div class="kpi-label">Recently Sunset</div><div class="kpi-value">{len(sunset_deps)}</div><div class="kpi-sub">Check alternative hosts or local models</div></div>
      <div class="card"><div class="kpi-label">Total Tracked</div><div class="kpi-value">{len(deprecations)}</div><div class="kpi-sub">Video, TTS &amp; STT API endpoints</div></div>
    </div>
    <div class="filter-bar" style="justify-content:space-between;align-items:center;">
      <select id="dep-filter" aria-label="Filter deprecations by status">
        <option value="ALL">All Statuses ({len(deprecations)})</option>
        <option value="upcoming">Upcoming Only ({len(upcoming_deps)})</option>
        <option value="sunset">Already Sunset ({len(sunset_deps)})</option>
      </select>
      <a class="btn" style="padding:5px 11px;font-size:12.5px;" href="../downloads/api-deprecations.csv" download="api-deprecations.csv">Download Live CSV &darr;</a>
    </div>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Endpoint</th><th>Status</th><th>Sunset Date</th><th>Replacement / Still Hosted</th><th>Source</th></tr></thead>
        <tbody id="dep-tbody">{"".join(dep_rows)}</tbody>
      </table>
    </div>
    {render_newsletter_section(root_prefix="../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/deprecations/",
        "AI Voice & Video API Deprecation & Sunset Tracker",
        "Live sunset countdowns, retired voice/video API endpoints, drop-in cloud replacements, and commercial-safe local alternatives updated daily.",
        dep_body,
        [("Home", "/"), ("Deprecations", "/deprecations/")],
        [
            ("Where do these deprecation dates come from?", "Dates are synced daily from LiteLLM's public model pricing and deprecation metadata, linking straight to each provider's official retirement notice."),
            ("What if a direct endpoint sunsets?", "Check the Still Hosted column for third-party hosts that may remain live, or switch to a commercial-safe open-weight local model with no vendor shutdown risk."),
            ("How can I get alerted before an API shuts down?", "Subscribe to VoiceVideoRadar Weekly above to receive weekly summaries of upcoming retirements and price shifts."),
        ],
        "VoiceVideoRadar API Deprecation Tracker",
        extra_scripts=dep_script,
        priority="0.9",
        csv_paths=["/downloads/api-deprecations.csv"],
    )

    # 4. /calculators/local-vs-api/
    route_options = "".join(
        f'<option value="{r["normalized_price_usd"]:.4f}" data-mod="{_esc(r["normalized_unit"])}">'
        f'{_esc(api_by_slug.get(r["model_slug"], {}).get("name", r["model_slug"]))} · {_esc(r["provider_label"])} ({_usd(r["normalized_price_usd"])}/{"min" if r["normalized_unit"]=="usd_per_min_video" else "10min"})'
        f"</option>"
        for r in sorted(api_routes, key=lambda x: (x["normalized_unit"], x["normalized_price_usd"]))
    )
    gpu_rows = "".join(
        f'<tr><td><strong>{_esc(g["name"])}</strong></td><td>{_esc(g["provider"])}</td><td class="mono">{_usd(g["hourly_usd"])}/hr</td><td><a href="{_esc(g["source_url"])}" target="_blank" rel="noopener">{_esc(g["notes"])} &nearr;</a></td></tr>'
        for g in gpu_baselines
    )
    calc_script = """
    <script>
      (function(){
        const routeSel = document.getElementById('calc-route');
        const unitsIn = document.getElementById('calc-units');
        const hwIn = document.getElementById('calc-hw');
        const gpuRateIn = document.getElementById('calc-gpu-rate');
        const outApi = document.getElementById('out-api');
        const outRent = document.getElementById('out-rent');
        const outLocal = document.getElementById('out-local');
        const outBreak = document.getElementById('out-break');
        function calc(){
          const opt = routeSel.options[routeSel.selectedIndex];
          const unitPrice = parseFloat(routeSel.value) || 0;
          const isVideo = (opt.dataset.mod === 'usd_per_min_video');
          const units = parseFloat(unitsIn.value) || 1;
          const hwCost = parseFloat(hwIn.value) || 0;
          const gpuHourly = parseFloat(gpuRateIn.value) || 0.59;
          const apiMonthly = unitPrice * units;
          // Approx throughput: video ~6 min/hr on RTX 4090, voice ~60 blocks (10h speech)/hr
          const hrsNeeded = units / (isVideo ? 6 : 60);
          const rentMonthly = hrsNeeded * gpuHourly;
          const powerMonthly = hrsNeeded * 0.35 * 0.15; // 350W GPU @ $0.15/kWh
          const netSavings = apiMonthly - powerMonthly;
          outApi.textContent = '$' + apiMonthly.toLocaleString(undefined, {minimumFractionDigits:2, maximumFractionDigits:2}) + '/mo';
          outRent.textContent = '$' + rentMonthly.toLocaleString(undefined, {minimumFractionDigits:2, maximumFractionDigits:2}) + '/mo';
          outLocal.textContent = '$' + powerMonthly.toLocaleString(undefined, {minimumFractionDigits:2, maximumFractionDigits:2}) + '/mo power';
          if (netSavings <= 0 || hwCost <= 0) {
            outBreak.textContent = 'API wins at this volume';
          } else {
            const months = hwCost / netSavings;
            outBreak.textContent = months < 1 ? '< 1 month payback' : (months.toFixed(1) + ' months payback');
          }
        }
        [routeSel, unitsIn, hwIn, gpuRateIn].forEach(el => el.addEventListener('input', calc));
        calc();
      })();
    </script>
    """
    calc_body = f"""
    <h1>Local GPU vs. Cloud API Break-Even Calculator</h1>
    <p class="lead">Compare monthly spend across Cloud APIs, RunPod/Vast.ai GPU rental, and buying local hardware using live normalized API pricing ({_esc(verified_date)}).</p>
    <div class="btn-row" style="margin-bottom:14px;">
      <a class="btn" style="padding:5px 11px;font-size:12.5px;" href="../../downloads/video-api-pricing.csv" download="video-api-pricing.csv">Download Video API CSV &darr;</a>
      <a class="btn" style="padding:5px 11px;font-size:12.5px;" href="../../downloads/voice-api-pricing.csv" download="voice-api-pricing.csv">Download Voice API CSV &darr;</a>
    </div>
    <div class="card">
      <div class="calc-grid">
        <div>
          <label for="calc-route" class="choice-label" style="display:block;">Cloud API Route</label>
          <select id="calc-route" style="width:100%;padding:9px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);">{route_options}</select>
        </div>
        <div>
          <label for="calc-units" class="choice-label" style="display:block;">Monthly Volume (min video / 10-min voice blocks)</label>
          <input id="calc-units" type="number" min="1" max="10000" value="120" style="width:100%;padding:9px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);" />
        </div>
        <div>
          <label for="calc-hw" class="choice-label" style="display:block;">Local Hardware Cost (USD)</label>
          <input id="calc-hw" type="number" min="0" step="50" value="1600" style="width:100%;padding:9px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);" />
        </div>
        <div>
          <label for="calc-gpu-rate" class="choice-label" style="display:block;">Rented GPU Rate (USD / hr)</label>
          <input id="calc-gpu-rate" type="number" min="0.1" step="0.05" value="0.59" style="width:100%;padding:9px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);" />
        </div>
      </div>
      <div class="grid grid-4" style="margin-top:18px;">
        <div class="calc-result-card"><div class="kpi-label">Cloud API</div><div class="kpi-value" id="out-api">$0.00/mo</div></div>
        <div class="calc-result-card"><div class="kpi-label">Rent Cloud GPU</div><div class="kpi-value" id="out-rent">$0.00/mo</div></div>
        <div class="calc-result-card"><div class="kpi-label">Local Power Cost</div><div class="kpi-value" id="out-local">$0.00/mo</div></div>
        <div class="calc-result-card" style="border-color:var(--primary);"><div class="kpi-label">Local Break-Even</div><div class="kpi-value" id="out-break" style="font-size:19px;">—</div></div>
      </div>
      <p class="disclosure-note">Estimates assume ~6 min video/hr or ~60 10-min voice blocks/hr on an RTX 4090-class GPU (350W @ $0.15/kWh). Actual throughput varies by model, quantization, and clip length.</p>
    </div>

    <h2>Reference Cloud GPU Hourly Baselines</h2>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>GPU Tier</th><th>Provider</th><th>Hourly Rate</th><th>Notes &amp; Source</th></tr></thead>
        <tbody>{gpu_rows}</tbody>
      </table>
    </div>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/calculators/local-vs-api/",
        "Local GPU vs. Cloud AI API Break-Even Calculator",
        "Interactive calculator comparing monthly AI video and voice API spend against RunPod GPU rental and buying a local RTX 3060, RTX 4090, or Mac Studio.",
        calc_body,
        [("Home", "/"), ("Local vs. API Calculator", "/calculators/local-vs-api/")],
        [
            ("How is local GPU payback calculated?", "Payback months equal your local hardware price divided by monthly Cloud API spend minus estimated electricity cost ($0.15/kWh at 350W active load)."),
            ("Are RunPod hourly prices live?", "RunPod hourly figures are clearly marked reference baselines verified via daily SHA-256 page-hash checks on runpod.io/pricing."),
            ("What if I want zero hardware upkeep?", "Renting spot GPUs (e.g., Vast.ai or RunPod) gives self-hosted unit economics with no upfront GPU purchase."),
        ],
        "VoiceVideoRadar Local vs API Break-Even Model",
        extra_scripts=calc_script,
        priority="0.9",
        csv_paths=["/downloads/video-api-pricing.csv", "/downloads/voice-api-pricing.csv"],
    )

    # ------------------------------------------------------------------
    # CLUSTER B (6): Individual Model Pricing & Host-Spread Pages
    # ------------------------------------------------------------------
    cluster_b_meta = {
        "kling": ("Kling API Pricing: fal.ai vs Replicate vs Runway", "Compare Kling 4.5, 4, and 2.5 Turbo API prices per minute across fal.ai, Replicate, and Runway, with price spread and local alternatives."),
        "veo": ("Google Veo 3.1 API Pricing: Vertex vs fal.ai", "Compare Google Veo 3.1, Fast, and Lite API cost per minute on Vertex AI vs fal.ai, audio inclusion, and local video alternatives."),
        "seedance": ("Seedance API Pricing: Host Spreads Compared", "Compare ByteDance Seedance 2.0 and 1.0 video API pricing per minute across Volcengine, fal.ai, US endpoints, Runway, and Replicate."),
        "wan-video": ("Wan Video API Pricing vs RunPod & Local 24GB", "Compare Alibaba Wan 3.0, 2.7, and 2.2 API rates across DashScope, fal.ai, and Replicate against running Wan 2.2 Apache-2.0 locally."),
        "runway-gen-4": ("Runway Gen-4 API Credit-to-Dollar Pricing", "Runway Gen-4.5 and Gen-4 Turbo API pricing breakdown ($0.01/credit to USD per minute), billing terms, and open-weight alternatives."),
        "elevenlabs": ("ElevenLabs API Cost per 10 Min Speech + Alts", "ElevenLabs v4, v4 Turbo, v3, and Flash v2.5 API cost per 10 minutes across direct vs Replicate PAYG, plus commercial-safe local TTS."),
    }
    for slug, (title, desc) in cluster_b_meta.items():
        m = api_by_slug.get(slug)
        if not m:
            continue
        m_routes = sorted(routes_by_model.get(slug, []), key=lambda x: x["normalized_price_usd"])
        unit_lbl = "USD / min" if m["modality"] == "video" else "USD / 10 min"
        rows_html = "".join(_route_row(r, m["name"], slug, "../../", unit_lbl, show_model=False) for r in m_routes)
        local_m = local_by_slug.get(m.get("local_alternative_slug") or "")
        m_snaps = [s for s in snapshots if s.get("model_slug") == slug][-10:]
        snap_html = (
            "<h2>Price Change History</h2><div class='table-wrap'><table class='responsive-cards'><thead><tr><th>Date</th><th>Provider</th><th>Old</th><th>New</th><th>Change</th></tr></thead><tbody>"
            + "".join(
                f'<tr><td class="mono">{_esc(_short_date(s["detected_at"]))}</td><td>{_esc(s["provider_id"])}</td><td class="mono">{_usd(s["old_normalized_usd"])}</td><td class="mono">{_usd(s["new_normalized_usd"])}</td><td class="mono">{s["pct_change"]:+.1f}%</td></tr>'
                for s in reversed(m_snaps)
            )
            + "</tbody></table></div>"
            if m_snaps
            else '<section style="margin-top:20px;"><h2>Price Change History</h2><div class="card" style="font-size:13.5px;color:var(--muted);">Monitoring started on <strong>' + _esc(verified_date) + '</strong>. Price changes detected by the daily sync job are appended automatically to our snapshot log.</div></section>'
        )
        spread_pct = float(m.get("price_spread_pct") or 0)
        spread_lbl = str(m.get("price_spread_label") or "comparable tier")
        spread_kpi_sub = (
            f"Same-tier spread ({_esc(spread_lbl)})"
            if spread_pct > 0
            else f"Single-host tiers across {len(m_routes)} endpoints"
        )
        spread_faq_ans = (
            f"On {spread_lbl}, the cross-host spread is {spread_pct:g}% across tracked providers."
            if spread_pct > 0
            else f"All tracked endpoints for {m['family']} are currently single-host tiers (0% cross-host spread)."
        )
        hub_href = "/api-pricing/video/" if m["modality"] == "video" else "/api-pricing/voice/"
        hub_label = "Video API Pricing" if m["modality"] == "video" else "Voice API Pricing"
        body = f"""
        <h1>{_esc(m['name'])} API Pricing</h1>
        <p class="lead">Live multi-host pricing normalized to <strong>{_esc(unit_lbl)}</strong>. Lowest active route: <strong>{_usd(m['best_price_usd_normalized'])}</strong> on <strong>{_esc(m['best_route_provider'])}</strong>. Last verified: <strong>{_esc(verified_date)}</strong>.</p>
        <div class="grid grid-3" style="margin-bottom:18px;">
          <div class="card"><div class="kpi-label">Cheapest Route</div><div class="kpi-value">{_usd(m['best_price_usd_normalized'])}</div><div class="kpi-sub">{_esc(unit_lbl)} on {_esc(m['best_route_provider'])}</div></div>
          <div class="card"><div class="kpi-label">Same-Tier Host Spread</div><div class="kpi-value">{spread_pct:g}%</div><div class="kpi-sub">{spread_kpi_sub}</div></div>
          <div class="card"><div class="kpi-label">Local VRAM Floor</div><div class="kpi-value">{_esc(fmt_vram_pair(local_m) if local_m else "N/A")}</div><div class="kpi-sub">{_esc(local_m['name'] if local_m else "No direct local alt")}</div></div>
        </div>
        <div class="table-wrap">
          <table class="responsive-cards">
            <thead><tr><th>Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">{_esc(unit_lbl)}</th><th class="num">Est. 10x</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
        </div>
        {_local_alt_card(local_m, "../../", helpers)}
        {snap_html}
        {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
        """
        _emit(
            f"/api-pricing/{slug}/",
            title,
            desc,
            body,
            [("Home", "/"), (hub_label, hub_href), (m["name"], f"/api-pricing/{slug}/")],
            [
                (f"What is the cheapest host for {m['family']}?", f"Currently {_esc(m['best_route_provider'])} offers the lowest tracked rate at {_usd(m['best_price_usd_normalized'])} ({unit_lbl})."),
                (f"What is the same-tier price spread on {m['family']} APIs?", spread_faq_ans),
                (f"Can I run a commercial-safe local alternative to {m['family']}?", f"Yes — see {local_m['name'] if local_m else 'our local model index'} for verified VRAM and license details."),
            ],
            f"{m['name']} API Pricing Dataset",
            priority="0.9",
        )

    # ------------------------------------------------------------------
    # CLUSTER C (4 net-new): Comparisons & Suno Music Alternatives
    # ------------------------------------------------------------------

    # 11. /compare/elevenlabs-vs-deepgram-vs-cartesia/
    edc_routes = sorted(
        [r for r in api_routes if r["model_slug"] in ("elevenlabs", "deepgram-aura", "cartesia-sonic")],
        key=lambda x: x["normalized_price_usd"],
    )
    edc_body = f"""
    <h1>ElevenLabs vs Deepgram vs Cartesia TTS Pricing</h1>
    <p class="lead">Side-by-side voice TTS API cost per <strong>10 minutes of speech (~9,000 characters)</strong>, credit expiration rules, and commercial-safe local replacements. Verified: <strong>{_esc(verified_date)}</strong>.</p>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Model &amp; Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">USD / 10 min</th><th class="num">Est. 10x</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr></thead>
        <tbody>{"".join(_route_row(r, api_by_slug[r["model_slug"]]["name"], r["model_slug"], "../../", "USD / 10 min") for r in edc_routes)}</tbody>
      </table>
    </div>
    {_local_alt_card(local_by_slug.get("kokoro-82m"), "../../", helpers)}
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/compare/elevenlabs-vs-deepgram-vs-cartesia/",
        "ElevenLabs vs Deepgram vs Cartesia API Pricing",
        "Compare ElevenLabs, Deepgram Aura, and Cartesia Sonic TTS costs per 10 minutes of speech, monthly credit lockup, and free local alternatives.",
        edc_body,
        [("Home", "/"), ("Voice API Pricing", "/api-pricing/voice/"), ("ElevenLabs vs Deepgram vs Cartesia", "/compare/elevenlabs-vs-deepgram-vs-cartesia/")],
        [
            ("Which is cheapest: ElevenLabs, Deepgram, or Cartesia?", f"The lowest tracked rate among the three is {edc_routes[0]['endpoint_id']} on {edc_routes[0]['provider_label']} at {_usd(edc_routes[0]['normalized_price_usd'])} per 10 minutes."),
            ("Which offers pay-as-you-go without expiring monthly credits?", "Deepgram PAYG and Replicate/Together wrappers bill per character with zero monthly minimum or expiring credits."),
            ("What local open-weight model replaces all three?", "Kokoro-82M (Apache-2.0, CPU-ready) and Chatterbox (MIT, 6 GB VRAM) run locally with no per-character charges."),
        ],
        "ElevenLabs vs Deepgram vs Cartesia Pricing Comparison",
    )

    # 12. /compare/fal-vs-replicate-video-pricing/
    fr_routes = sorted(
        [r for r in api_routes if r["normalized_unit"] == "usd_per_min_video" and r["provider_id"] in ("fal", "replicate")],
        key=lambda x: (x["model_slug"], x["normalized_price_usd"]),
    )
    fr_body = f"""
    <h1>fal.ai vs Replicate Video API Pricing Spread</h1>
    <p class="lead">Compare normalized per-minute rates for Kling, Seedance, Wan, Veo, and MiniMax across fal.ai and Replicate side-by-side. Verified: <strong>{_esc(verified_date)}</strong>.</p>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Model &amp; Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">USD / min</th><th class="num">Est. 10x</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr></thead>
        <tbody>{"".join(_route_row(r, api_by_slug[r["model_slug"]]["name"], r["model_slug"], "../../", "USD / min") for r in fr_routes)}</tbody>
      </table>
    </div>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/compare/fal-vs-replicate-video-pricing/",
        "fal.ai vs Replicate Video API Pricing Compared",
        "Side-by-side price spread table comparing identical AI video generation models hosted on fal.ai and Replicate, normalized per minute.",
        fr_body,
        [("Home", "/"), ("Video API Pricing", "/api-pricing/video/"), ("fal.ai vs Replicate", "/compare/fal-vs-replicate-video-pricing/")],
        [
            ("Are fal.ai and Replicate prices identical for the same model?", "No — several Kling, Seedance, and Wan endpoints carry different per-second rates across hosts; check the endpoint table above before wiring production."),
            ("Do fal.ai or Replicate require monthly credit commitments?", "Both support pay-as-you-go billing on standard endpoints without expiring monthly subscriptions."),
            ("How often are these host spreads refreshed?", "Every day at 06:00 UTC via LiteLLM public cost JSON (plus live fal.ai API when FAL_KEY is configured)."),
        ],
        "fal.ai vs Replicate Video Pricing Comparison",
    )

    # 13. /compare/kling-vs-veo-vs-runway-pricing/
    kvr_routes = sorted(
        [r for r in api_routes if r["model_slug"] in ("kling", "veo", "runway-gen-4")],
        key=lambda x: x["normalized_price_usd"],
    )
    kvr_body = f"""
    <h1>Kling vs Veo vs Runway Gen-4 API Pricing</h1>
    <p class="lead">Normalized cost per <strong>1 minute of generated video</strong> across resolution, native audio flags, and host routes. Verified: <strong>{_esc(verified_date)}</strong>.</p>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Model &amp; Endpoint</th><th>Host &amp; Tier</th><th>Raw Rate</th><th class="num">USD / min</th><th class="num">Est. 10x</th><th>Billing Terms</th><th>Source</th><th>Alert</th></tr></thead>
        <tbody>{"".join(_route_row(r, api_by_slug[r["model_slug"]]["name"], r["model_slug"], "../../", "USD / min") for r in kvr_routes)}</tbody>
      </table>
    </div>
    {_local_alt_card(local_by_slug.get("wan-2-2"), "../../", helpers)}
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/compare/kling-vs-veo-vs-runway-pricing/",
        "Kling vs Veo vs Runway Gen-4 API Pricing (USD/Min)",
        "Compare commercial video API cost per minute for Kling 4.5, Google Veo 3.1, and Runway Gen-4.5/Turbo with audio badges and local alternatives.",
        kvr_body,
        [("Home", "/"), ("Video API Pricing", "/api-pricing/video/"), ("Kling vs Veo vs Runway", "/compare/kling-vs-veo-vs-runway-pricing/")],
        [
            ("Which commercial video API is cheapest per minute?", f"The lowest tracked rate is {kvr_routes[0]['endpoint_id']} on {kvr_routes[0]['provider_label']} at {_usd(kvr_routes[0]['normalized_price_usd'])} per minute."),
            ("Which of Kling, Veo, or Runway includes native audio?", "Google Veo 3.1 standard and fast routes include native synchronized audio; Veo Lite and standard Kling/Runway routes listed above are video-only."),
            ("What open-weight video model can I legally sell with locally?", "Wan 2.2 carries Apache-2.0 code and weights (16–24 GB VRAM) with zero revenue or geographic caps."),
        ],
        "Kling vs Veo vs Runway Pricing Comparison",
    )

    # 14. /alternatives/suno-open-source-commercial/
    music_models = [m for m in local_models if m.get("category") == "Music & Audio Gen"]
    music_rows = "".join(
        f'<tr><td><a href="../../models/{_esc(m["slug"])}/"><strong>{_esc(m["name"])}</strong></a></td>'
        f'<td data-label="License Verdict">{render_license_verdict(m)}</td>'
        f'<td class="mono" data-label="Hardware">{_esc(fmt_vram_pair(m))} · {_esc(fmt_mac_ram(m))}</td>'
        f'<td class="num" data-label="HF 30d">{_esc(fmt_num(m["live_metrics"]["huggingface"]["downloads_30d"]))}</td></tr>'
        for m in music_models
    )
    suno_body = f"""
    <h1>Open-Source Suno Alternatives (Commercial-Safe Audit)</h1>
    <p class="lead">Every open-weight AI music and audio generation model audited for commercial safety, VRAM requirements, and non-commercial license traps. Checked: <strong>{_esc(verified_date)}</strong>.</p>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Model</th><th>Commercial License</th><th>Hardware Floor</th><th class="num">HF 30d</th></tr></thead>
        <tbody>{music_rows}</tbody>
      </table>
    </div>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/alternatives/suno-open-source-commercial/",
        "Open-Source Suno Alternatives: Commercial License Audit",
        "Compare commercial-safe open-source AI music models replacing Suno and Udio, flagging non-commercial weights and missing license metadata.",
        suno_body,
        [("Home", "/"), ("Music & Audio Gen", "/category/music-audio-gen/"), ("Suno Alternatives", "/alternatives/suno-open-source-commercial/")],
        [
            ("Which open-source music models are commercial-safe?", "Only entries labeled Commercial-Safe with verified permissive code and weights (no geo/revenue caps) should be used in commercial products; Needs Review entries must be verified first."),
            ("Why are several trending music repos labeled Needs Review?", "Many Hugging Face music releases omit explicit weights license files or apply custom/OpenRAIL terms requiring manual legal review."),
            ("How much VRAM do local music generators need?", "Verified hardware floors are listed on each model card above; entries without verified parameter counts are labeled Not verified yet."),
        ],
        "Open-Source Suno Alternatives License Dataset",
    )

    # ------------------------------------------------------------------
    # CLUSTER D (2 net-new): Hardware 12GB Bridge & Complete License Matrix
    # ------------------------------------------------------------------

    # 15. /hardware/rtx-3060-12gb/
    fits_12 = sorted(
        [m for m in local_models if m.get("min_vram_gb") is not None and m["min_vram_gb"] <= 12],
        key=lambda x: (0 if x.get("commercial_status") == "commercial_safe" else 1, -x["live_metrics"]["huggingface"]["downloads_30d"]),
    )
    rows_12 = "".join(
        f'<tr><td><a href="../../models/{_esc(m["slug"])}/"><strong>{_esc(m["name"])}</strong></a><div class="lic-meta">{_esc(m["category"])}</div></td>'
        f'<td data-label="License Verdict">{render_license_verdict(m)}</td>'
        f'<td class="mono" data-label="VRAM">{_esc(fmt_vram_pair(m))}</td>'
        f'<td data-label="12GB Fit"><span class="badge {"badge-success" if m["min_vram_gb"] <= 8 else "badge-warning"}">{"Smooth (FP16/FP8)" if m["min_vram_gb"] <= 8 else "Tight (Q4 / Offload)"}</span></td></tr>'
        for m in fits_12
    )
    gpu12_body = f"""
    <h1>Best Local AI Models for RTX 3060 12GB VRAM</h1>
    <p class="lead"><strong>{len(fits_12)}</strong> open-source voice, video, and music model families verified to fit inside <strong>12 GB VRAM</strong>. Models above 12 GB (like Wan 2.2) work better via <a href="../../api-pricing/video/">Cloud Video APIs</a> or RunPod.</p>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Model</th><th>Commercial License</th><th>Min / Rec VRAM</th><th>12GB Fit</th></tr></thead>
        <tbody>{rows_12}</tbody>
      </table>
    </div>
    <div class="card" style="margin-top:18px;">
      <strong>Need 14B–27B video models on a 12 GB card?</strong> Compare <a href="../../api-pricing/video/">live Video API pricing</a> vs. <a href="../../calculators/local-vs-api/">renting a 24 GB RTX 4090</a>.
    </div>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/hardware/rtx-3060-12gb/",
        "RTX 3060 12GB AI Models: Voice, Video & License Guide",
        "Complete list of open-source voice, STT, and video AI models that fit in 12 GB VRAM (FP16 vs quantized), with commercial license verdicts.",
        gpu12_body,
        [("Home", "/"), ("Hardware Hubs", "/hardware/"), ("RTX 3060 12GB", "/hardware/rtx-3060-12gb/")],
        [
            ("How many tracked models fit in an RTX 3060 12GB?", f"{len(fits_12)} canonical model families in our catalog have a verified minimum VRAM floor of 12 GB or less."),
            ("Can an RTX 3060 12GB run open-source video generation?", "Tight quantized models at 8–12 GB minimum VRAM can run shorter clips with CPU offload, while 16–24 GB models like Wan 2.2 are faster on a rented 24 GB GPU or via cloud API."),
            ("Which models are commercial-safe on 12 GB VRAM?", "Filter for the green Commercial-Safe badge above (e.g., Kokoro-82M, Chatterbox, VoxCPM2, whisper-large-v3-turbo, Faster-Whisper)."),
        ],
        "RTX 3060 12GB Compatible AI Models Dataset",
    )

    # 16. /licenses/commercial-safe-ai-audio-video/
    lic_sorted = sorted(
        local_models,
        key=lambda x: (
            {"commercial_safe": 0, "geo_or_revenue_cap": 1, "needs_review": 2, "split_non_commercial": 3, "archived_non_commercial": 4}.get(x.get("commercial_status", ""), 5),
            x["name"].lower(),
        ),
    )
    lic_rows = "".join(
        f'<tr data-status="{_esc(m.get("commercial_status", ""))}">'
        f'<td><a href="../../models/{_esc(m["slug"])}/"><strong>{_esc(m["name"])}</strong></a><div class="lic-meta">{_esc(m["category"])}</div></td>'
        f'<td data-label="Verdict">{render_license_verdict(m)}</td>'
        f'<td data-label="Terms">{_esc(m.get("geo_restrictions") or "None")}</td>'
        f'<td class="mono" data-label="VRAM">{_esc(fmt_vram_pair(m))}</td></tr>'
        for m in lic_sorted
    )
    safe_n = sum(1 for m in local_models if m.get("commercial_status") == "commercial_safe")
    cond_n = sum(1 for m in local_models if m.get("commercial_status") == "geo_or_revenue_cap")
    nr_n = sum(1 for m in local_models if m.get("commercial_status") == "needs_review")
    nc_n = sum(1 for m in local_models if m.get("commercial_status") in ("split_non_commercial", "archived_non_commercial"))
    lic_body = f"""
    <h1>Commercial-Safe AI Audio &amp; Video License Audit</h1>
    <p class="lead">Complete split-license audit across all <strong>{len(local_models)}</strong> open-weight voice, video, and music families: <strong>{safe_n}</strong> Commercial-Safe · <strong>{cond_n}</strong> Conditional/Capped · <strong>{nr_n}</strong> Needs Review · <strong>{nc_n}</strong> NC traps.</p>
    <div class="btn-row" style="margin-bottom:14px;">
      <a class="btn" style="padding:5px 11px;font-size:12.5px;" href="../../downloads/commercial-safe-local-models.csv" download="commercial-safe-local-models.csv">Download Live CSV &darr;</a>
    </div>
    <div class="table-wrap">
      <table class="responsive-cards">
        <thead><tr><th>Model Family</th><th>License Verdict &amp; Source</th><th>Geo / Cap Terms</th><th>VRAM Floor</th></tr></thead>
        <tbody>{lic_rows}</tbody>
      </table>
    </div>
    {render_newsletter_section(root_prefix="../../", headline=ALERT_HEADLINE, subcopy=ALERT_SUBCOPY)}
    """
    _emit(
        "/licenses/commercial-safe-ai-audio-video/",
        "Commercial-Safe AI Audio & Video Licenses (Audit)",
        "Complete split-license audit separating commercial-safe MIT and Apache-2.0 voice/video AI models from CC-BY-NC weights, geo bans, and revenue caps.",
        lic_body,
        [("Home", "/"), ("Commercial License Audit", "/licenses/commercial-safe-ai-audio-video/")],
        [
            ("What makes an open AI model a split-license trap?", "Many repos publish code under MIT or Apache-2.0 while releasing trained weights under CC-BY-NC-4.0 or dataset-inherited non-commercial terms."),
            ("What does Needs Review mean on this page?", "Any model with missing, ambiguous, custom (e.g., OpenRAIL), or research-caveat license language is labeled Needs Review and excluded from Commercial-Safe recommendations."),
            ("How often are official LICENSE links re-checked?", "Every automated daily pipeline run verifies upstream GitHub and Hugging Face metadata and stamps each verdict with its actual Checked date."),
        ],
        "VoiceVideoRadar Commercial License Audit Dataset",
        priority="0.9",
        csv_paths=["/downloads/commercial-safe-local-models.csv"],
    )


def _to_rfc2822(iso_str: str | None) -> str:
    if iso_str:
        try:
            parsed = dt.datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return format_datetime(parsed.astimezone(dt.timezone.utc), usegmt=True)
        except Exception:
            pass
    return format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)


def build_changes_rss(
    site_url: str,
    snapshots: list[dict[str, Any]],
    deprecation_events: list[dict[str, Any]],
    generated_at_iso: str | None = None,
    api_by_slug: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Emits RSS 2.0 XML from verified price moves (>=15%) and newly added deprecations."""
    base = site_url.rstrip("/")
    feed_url = f"{base}/feed/changes.xml"
    lookup = api_by_slug or {}
    items: list[dict[str, str]] = []

    for s in snapshots:
        pct = float(s.get("pct_change") or 0)
        if abs(pct) < 15.0:
            continue
        slug = str(s.get("model_slug") or "")
        prov = str(s.get("provider_id") or "")
        direction = "dropped" if pct < 0 else "increased"
        if slug in CLUSTER_B_SLUGS:
            link = f"{base}/api-pricing/{slug}/"
        elif lookup.get(slug, {}).get("modality") in ("voice_tts", "voice_stt"):
            link = f"{base}/api-pricing/voice/"
        else:
            link = f"{base}/api-pricing/video/"
        old_p = float(s.get("old_normalized_usd") or 0)
        new_p = float(s.get("new_normalized_usd") or 0)
        det = str(s.get("detected_at") or generated_at_iso or "")
        note = str(s.get("note") or "").strip()
        items.append(
            {
                "sort_key": det,
                "title": f"Price {direction} {abs(pct):.1f}%: {slug} on {prov}",
                "link": link,
                "guid": f"price:{s.get('route_id', slug)}:{det}",
                "category": "Price Change",
                "pub_date": _to_rfc2822(det),
                "description": (
                    f"{s.get('route_id', slug)} ({prov}) moved from ${old_p:.2f} to ${new_p:.2f} "
                    f"({pct:+.1f}%). {note}".strip()
                ),
            }
        )

    for d in deprecation_events:
        det = str(d.get("detected_at") or d.get("first_seen_at") or generated_at_iso or "")
        model_name = str(d.get("model_name") or d.get("endpoint_id") or "API endpoint")
        prov = str(d.get("provider_id") or "")
        sunset = str(d.get("sunset_date") or "")
        rep = str(d.get("replacement_model_slug") or "see tracker")
        src = str(d.get("source_url") or "")
        items.append(
            {
                "sort_key": det,
                "title": f"Deprecation notice: {model_name} ({prov}) sunsets {sunset}",
                "link": f"{base}/deprecations/",
                "guid": f"deprecation:{d.get('event_id') or d.get('id') or model_name}",
                "category": "Deprecation",
                "pub_date": _to_rfc2822(det),
                "description": (
                    f"Endpoint {model_name} on {prov} ({d.get('modality', 'audio/video')}) "
                    f"scheduled to sunset on {sunset}. Suggested replacement: {rep}. "
                    f"Source: {src}".strip()
                ),
            }
        )

    items.sort(key=lambda x: x["sort_key"], reverse=True)
    item_blocks = []
    for it in items[:50]:
        item_blocks.append(
            "    <item>\n"
            f"      <title>{xml_escape(it['title'])}</title>\n"
            f"      <link>{xml_escape(it['link'])}</link>\n"
            f"      <guid isPermaLink=\"false\">{xml_escape(it['guid'])}</guid>\n"
            f"      <category>{xml_escape(it['category'])}</category>\n"
            f"      <pubDate>{xml_escape(it['pub_date'])}</pubDate>\n"
            f"      <description>{xml_escape(it['description'])}</description>\n"
            "    </item>"
        )

    items_xml = ("\n" + "\n".join(item_blocks) + "\n") if item_blocks else "\n"
    build_date = _to_rfc2822(generated_at_iso)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>VoiceVideoRadar Price &amp; Deprecation Changes</title>\n"
        f"    <link>{xml_escape(base)}/</link>\n"
        "    <description>Automated feed of verified cloud AI voice/video API price moves (15%+) and newly announced endpoint deprecations.</description>\n"
        "    <language>en-us</language>\n"
        f"    <lastBuildDate>{xml_escape(build_date)}</lastBuildDate>\n"
        f'    <atom:link href="{xml_escape(feed_url)}" rel="self" type="application/rss+xml" />'
        f"{items_xml}"
        "  </channel>\n"
        "</rss>\n"
    )

