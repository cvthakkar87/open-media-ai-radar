# 15-Minute Launch & Passive Monetization Checklist

Everything in **Open Voice, Video & Music AI Radar** runs as a **100% static website (`site/`)** auto-updated daily at `06:00 UTC` by GitHub Actions — zero servers to patch, zero databases to manage, and \$0/month hosting.

---

## Step 1: Buy a Domain & Push to GitHub (~5 min)

1. Register a clean `.com` domain (e.g., `voicevideoradar.com`, `openmediaradar.com`, or `canmygpurunit.com`) via **Cloudflare Registrar** (at-cost pricing, ~\$10/yr) or Namecheap.
2. Create a new GitHub repository (public or private) and push this directory:
   ```bash
   git init -b main
   git add .
   git commit -m "Initial Open Voice & Video AI Radar launch"
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```
3. Confirm GitHub Actions is enabled (**Settings → Actions → General → Read and write permissions** so the daily `06:00 UTC` workflow can commit updated `data/` and `site/` files automatically).

---

## Step 2: Deploy Free Static Hosting (~3 min)

Pick **one** of these three zero-cost options (Cloudflare Pages is recommended for unlimited free bandwidth):

### Option A: Cloudflare Pages (Recommended — Free & Unlimited Bandwidth)
1. Open [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages → Create → Pages → Connect to Git**.
2. Select your repository and set:
   - **Production branch:** `main`
   - **Build command:** *(leave blank — `site/` is already pre-built by GitHub Actions)*
   - **Build output directory:** `site`
3. Attach your custom domain under **Custom domains**.
4. Cloudflare Pages automatically applies `site/_headers` (security + 1-year immutable asset caching). Every morning at `06:00 UTC`, when GitHub Actions commits refreshed pages, Cloudflare automatically redeploys in ~15 seconds.

### Option B: GitHub Pages (Zero Extra Accounts)
1. In your GitHub repo, go to **Settings → Pages → Build and deployment → Source** and pick **GitHub Actions**.
2. The included `.github/workflows/deploy-pages.yml` workflow will automatically publish `site/` on every push and after every daily 06:00 UTC refresh.
3. Add your custom domain in **Settings → Pages → Custom domain**.

### Option C: Vercel
1. Import your GitHub repository at [vercel.com/new](https://vercel.com/new).
2. `vercel.json` is already configured with `"outputDirectory": "site"`, clean URLs, and security headers — just click **Deploy** and attach your domain.

---

## Step 3: Submit to Google Search Console (~2 min)

1. Open [Google Search Console](https://search.google.com/search-console) and verify your domain (automatic via DNS if using Cloudflare).
2. Go to **Sitemaps** and submit:
   ```text
   https://<your-domain>/sitemap.xml
   ```
3. Google will automatically discover and crawl all **755+ pages** (and every new Hugging Face model page auto-added in the future).

---

## Step 4: Turn On Passive Monetization (~5 min)

All monetization IDs live in one single file: **`monetization.json`** (or you can set them as GitHub Repository Variables under **Settings → Secrets and variables → Actions → Variables** so you never commit IDs in git).

| Stream | What to Sign Up For | Where to Paste Your ID |
| --- | --- | --- |
| **1. Cloud GPU Affiliates** *(Day 1)* | **RunPod** (`runpod.io` Affiliate), **Vast.ai** Referral, **Fal.ai** Partner | `affiliates.cloud_gpu.*_url` in `monetization.json` (or `RUNPOD_AFFILIATE_URL` repo var) |
| **2. Amazon Associates** *(Day 1)* | [affiliate-program.amazon.com](https://affiliate-program.amazon.com/) for Mac Studio / RTX GPU / NVMe / Mic upgrades | `affiliates.amazon.associate_tag` (or `AMAZON_TAG` repo var) |
| **3. Self-Serve Pro Alerts** *(Day 1)* | Create a recurring **Stripe Payment Link** (`$15/mo`) + free **Beehiiv** newsletter signup link | `pro_alerts.stripe_payment_link` & `pro_alerts.free_newsletter_url` (or `STRIPE_PAYMENT_LINK` repo var) |
| **4. Display Ads** *(Once indexed, ~2–4 weeks)* | **Google AdSense** (`adsense.google.com`) or **Carbon Ads** (`carbonads.net` — higher dev RPM) | `ads.adsense_publisher_id` + `ads.adsense_slot_inline` (or `ADSENSE_PUB_ID` / `ADSENSE_SLOT_INLINE` repo vars) |

### How `ads.txt` and Compliance Work Automatically
- As soon as you add `adsense_publisher_id` (e.g., `ca-pub-1234567890123456`) and rebuild (`python3 scripts/generate_seo_site.py` or trigger the GitHub Action manually), the generator automatically:
  1. Injects the AdSense async `<script>` into every page's `<head>`.
  2. Renders responsive `<ins class="adsbygoogle">` slots on the homepage, every model dossier, every "Can [Device] run [Model]?" page, every hardware hub, and every comparison page.
  3. Writes a verified `site/ads.txt` line (`google.com, pub-..., DIRECT, f08c47fec0942fa0`).
- All affiliate links already include `rel="sponsored noopener"` and FTC affiliate disclosures.
- All Google AdSense trust pages (`/about/`, `/privacy/`, `/contact/`, `/alerts/`) are already generated and linked from the site footer.

---

## Ongoing Maintenance (~15–30 Minutes / Month)

- **Daily (Automatic):** GitHub Actions runs all 5 agents at `06:00 UTC`, discovers trending Hugging Face Voice/Video/Music models, audits split licenses, refreshes GitHub/HF/arXiv metrics, rebuilds all static SEO pages + `sitemap.xml`, and pushes to trigger an instant edge deploy.
- **Once a month (You):** Glance at Google Search Console & AdSense/affiliate dashboards, and optionally approve payouts.
