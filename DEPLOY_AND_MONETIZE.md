# 15-Minute Launch & Staged Monetization Checklist

Everything in **Open Voice, Video & Music AI Radar** runs as a **100% static website (`site/`)** auto-updated daily at `06:00 UTC` by GitHub Actions — zero servers to patch, zero databases to manage, and \$0/month hosting.

---

## Step 1: Enable Daily GitHub Actions Permission (~15 sec)

1. Open your GitHub repository → **Settings → Actions → General → Workflow permissions**.
2. Select **Read and write permissions** and click **Save** so the daily `06:00 UTC` pipeline can commit updated `data/history/` archives and refreshed `site/` pages automatically.

---

## Step 2: Deploy Free Static Hosting on Cloudflare Pages (~3 min)

1. Open [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages → Create → Pages → Connect to Git**.
2. Select your repository (`cvthakkar87/open-media-ai-radar`) and configure:
   - **Production branch:** `main`
   - **Build command:** *(leave blank — `site/` is already pre-built)*
   - **Build output directory:** `site`
3. Attach your custom domain (`voicevideoradar.com`) under **Custom domains**.
4. Cloudflare Pages automatically applies `site/_headers` (security + 1-year immutable asset caching) and redeploys in ~15 seconds whenever the daily `06:00 UTC` bot commits updates.

---

## Step 3: Submit Staged Sitemap to Google Search Console (~2 min)

1. Open [Google Search Console](https://search.google.com/search-console) and verify `voicevideoradar.com`.
2. Go to **Sitemaps** and submit:
   ```text
   https://voicevideoradar.com/sitemap.xml
   ```
3. **Why Day-1 `sitemap.xml` lists only ~71 core pages:**
   - By default (`"seo": { "index_long_tail_pages": false }` in `monetization.json`), only your **~71 highest-value core pages** (homepage, 52 enriched model dossiers, 7 hardware hubs, 6 category pages, daily papers, and 4 trust/sponsor pages) are `index, follow` and listed in `sitemap.xml`.
   - The `684` device-fit and head-to-head comparison permutations remain live and clickable for visitors, but are marked `<meta name="robots" content="noindex, follow">` and **omitted from `sitemap.xml`** so Google focuses crawl budget on rich core pages with zero thin-content penalties.
   - **Phase 2 (Once Search Console shows steady indexing & early backlinks):** Set `"index_long_tail_pages": true` in `monetization.json` (or add GitHub repo variable `INDEX_LONG_TAIL=true`) to gradually unlock all 755+ pages into `sitemap.xml`.

---

## Step 4: Turn On Staged Passive Monetization (~5 min)

All monetization switches live in **`monetization.json`** (or GitHub Repository Variables under **Settings → Secrets and variables → Actions → Variables**).

| Phase | Stream | Action |
| --- | --- | --- |
| **Day 1 (Primary)** | **Cloud GPU Affiliates** (RunPod, Vast.ai, Fal.ai) | Sign up and paste your referral URLs into `affiliates.cloud_gpu.*_url` (or `RUNPOD_AFFILIATE_URL`). Shown right on Tight / Needs Cloud GPU verdicts where ad-block-immune intent is highest. |
| **Day 1 (Zero friction)** | **Direct Sponsor Slot (`/sponsor/`)** | Already live—allows GPU hosts or inference APIs to inquire directly about sponsoring a category or hardware hub with zero subscription support overhead. |
| **Once Traffic Steadies (~3–5K+ visits/mo)** | **Amazon Associates** | Kept `enabled: false` at launch so you don't trip Amazon's 180-day, 3-sale account closure rule. Flip `"enabled": true` and paste `associate_tag` once organic traffic is steady. |
| **Once Indexed (~10K+ visits/mo)** | **Display Ads (Carbon Ads / Google AdSense)** | Paste `carbon_serve_id` (best for dev/creator audiences) or `adsense_publisher_id` + `adsense_slot_inline` (auto-generates `site/ads.txt`). |

### Compliance Check Before Turning On Display Ads
- **Automated Catalog Gate:** Agent 0 (`agents/hf_discovery.py`) automatically blocks clinical, medical, biomedical, pharma, biotech, radiology, EHR, and HIPAA keywords across both Hugging Face model names and README/tags so healthcare-adjacent speech models cannot enter the catalog.
- **AdSense Category Blocking (Required if using AdSense):** Before enabling Google AdSense, go to **AdSense → Brand safety → Content → Blocking controls → Sensitive & General categories** and block **Health / Pharmaceuticals / Drugs** and **Finance / Investing** so third-party ad networks never render restricted-sector ads on your pages.
