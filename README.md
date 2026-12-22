# Open Voice & Video AI Radar — Multi-Page Programmatic SEO Site

An autonomous, 4-agent open-source intelligence platform generating **~200 static SEO pages** covering **Text-to-Speech, Voice Cloning, Speech-to-Text, Speech-to-Speech, and AI Video Generation models**—complete with **"Can [Mac/GPU] run [Model]?"** verdicts, **"[Model A] vs [Model B]"** comparisons, commercial/geo license auditing, JSON-LD structured data, and `sitemap.xml`.

## Programmatic Page Architecture (`site/`)
- `/` — Interactive searchable radar homepage
- `/models/<model>/` — 18 dedicated model dossiers (`SoftwareApplication` JSON-LD)
- `/can-it-run/<device>/<model>/` — 108 *"Can [Mac/GPU] run [Model]?"* pages (`FAQPage` JSON-LD)
- `/hardware/<device>/` — 6 device hub pages (*CPU Laptop, MacBook 16GB, Mac 32GB+, RTX 8GB, RTX 16GB, RTX 24GB+*)
- `/compare/<modelA>-vs-<modelB>/` — 58 intra-domain head-to-head comparison pages (`FAQPage` JSON-LD)
- `/category/<category>/` — 5 category hubs + `/papers/` daily arXiv scout
- `/sitemap.xml` & `/robots.txt`

## Running Locally

```bash
# 1. Refresh live GitHub, Hugging Face & arXiv data via 4 agents
python3 agents/pipeline.py

# 2. Generate all static SEO pages under site/
SITE_URL="https://yourdomain.com" python3 scripts/generate_seo_site.py
```

## Zero-Maintenance Hosting
Connect this repo to **Cloudflare Pages**, **Vercel**, or **GitHub Pages** with publish directory set to `site/` (no build command needed—GitHub Actions regenerates `site/` daily at 06:00 UTC).
