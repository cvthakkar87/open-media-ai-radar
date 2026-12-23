#!/usr/bin/env python3
"""
Agent 0: Autonomous Hugging Face Discovery Agent

Scans live Hugging Face Voice, Speech, Video, and Music/Audio endpoints daily,
filters out GGUF/FP8/LoRA repackage mirrors, parses model cards for commercial/geo
license traps and parameter/safetensors VRAM floors, and writes verified new models
into data/discovered_models.json for automatic promotion into the SEO catalog.

Zero third-party dependencies (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
SEED_PATH = ROOT_DIR / "seed_models.json"
DATA_DIR = ROOT_DIR / "data"
DISCOVERED_PATH = DATA_DIR / "discovered_models.json"

USER_AGENT = "OpenVoiceVideoAIRadar-DiscoveryAgent/0.2 (+https://voicevideoradar.com)"

# Known community quantizer / repackager orgs (not original model creators)
BLOCKED_ORGS = {
    "quantstack", "unsloth", "bartowski", "calcuis", "comfy-org", "serveurperso",
    "sfumato-ai", "drbaph", "audio-cpp", "kijai", "city96", "mradermacher",
    "warmbloodaban", "dataifyresearch", "vrgamedevgirl84", "goldhub", "remsky",
    "t8star", "jonatasgrosman", "systran",
}

# Derivative repackage markers to exclude from canonical model pages
BLOCKED_SUBSTRINGS = (
    "gguf", "fp8", "fp16", "int4", "int8", "awq", "gptq", "lora", "comfy",
    "quant", "bnb", "mlx-", "4bit", "8bit", "onnx", "tuner", "fusionix",
    "singularity", "diffusers", "coreml", "v2-test", "merged", "pruned",
)

# Strict compliance exclusion: never index medical, clinical, pharma, biotech, or healthcare ASR/audio models
RESTRICTED_SECTOR_KEYWORDS = (
    "clinical", "medical", "biomed", "biomedical", "patient", "pharma",
    "pharmaceutical", "biotech", "radiology", "pathology", "oncology",
    "ehr", "hipaa", "healthcare", "hospital", "diagnostic", "drug discovery",
    "drug-discovery", "medasr", "medwhisper", "clinical-asr", "clinician",
)
_RESTRICTED_RE = re.compile(
    r"(?:^|[^a-z0-9])(" + "|".join(re.escape(k) for k in RESTRICTED_SECTOR_KEYWORDS) + r")(?:$|[^a-z0-9])",
    re.I,
)


def is_restricted_sector(text: str) -> bool:
    return bool(text and _RESTRICTED_RE.search(text))

# Map existing seed families so we don't duplicate curated seed models
SEED_FAMILY_KEYWORDS = {
    "kokoro": "kokoro-82m",
    "xtts": "coqui-xtts",
    "chatterbox": "chatterbox",
    "qwen3-tts": "qwen3-tts",
    "cosyvoice": "cosyvoice",
    "fish-speech": "fish-speech",
    "f5-tts": "f5-tts",
    "dia-1.6b": "dia",
    "orpheus": "orpheus-tts",
    "moshi": "moshi",
    "faster-whisper": "faster-whisper",
    "moonshine": "moonshine",
    "qwen3-asr": "qwen3-asr",
    "wan2.2-t2v-a14b": "wan-2-2",
    "wan2.2-i2v-a14b": "wan-2-2",
    "ltx-video": "ltx-video",
    "hunyuanvideo": "hunyuanvideo",
    "cogvideox": "cogvideox",
    "skyreels-v2": "skyreels-v2",
}

PIPELINE_TAG_CONFIG = [
    ("text-to-speech", "Text-to-Speech", "ElevenLabs / OpenAI TTS"),
    ("text-to-video", "Video Generation", "Sora / Runway / Kling"),
    ("image-to-video", "Video Generation", "Runway / Veo / Pika"),
    ("automatic-speech-recognition", "Speech-to-Text", "Deepgram / AssemblyAI"),
    ("text-to-audio", "Music & Audio Gen", "Suno / Udio / ElevenLabs SFX"),
]


def http_get(url: str, headers: dict[str, str] | None = None, timeout: int = 12) -> tuple[int, str]:
    hdrs = {"User-Agent": USER_AGENT}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, str(exc)
    except Exception as exc:
        return 0, str(exc)


class HuggingFaceDiscoveryAgent:
    """Autonomously discovers, filters, and enriches trending open Voice & Video models from HF."""

    NAME = "Agent 0: HF Discovery Scout"

    def __init__(self, min_likes: int = 250, min_downloads: int = 3000, max_new_total: int = 34) -> None:
        self.min_likes = min_likes
        self.min_downloads = min_downloads
        self.max_new_total = max_new_total
        self.headers: dict[str, str] = {}
        if os.getenv("HF_TOKEN"):
            self.headers["Authorization"] = f"Bearer {os.getenv('HF_TOKEN')}"

    def discover(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        seeds = json.loads(SEED_PATH.read_text(encoding="utf-8"))
        seed_hf_ids = {(s.get("huggingface_id") or "").lower() for s in seeds if s.get("huggingface_id")}
        seed_slugs = {s["slug"] for s in seeds}

        existing_discovered: dict[str, dict[str, Any]] = {}
        if DISCOVERED_PATH.exists():
            try:
                for item in json.loads(DISCOVERED_PATH.read_text(encoding="utf-8")):
                    existing_discovered[item["slug"]] = item
            except Exception:
                pass

        raw_candidates: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        rejected_spam = 0
        rejected_duplicate = 0

        for pipe_tag, default_cat, default_saas in PIPELINE_TAG_CONFIG:
            for sort_by in ("likes", "trendingScore"):
                url = (
                    f"https://huggingface.co/api/models?"
                    f"pipeline_tag={pipe_tag}&sort={sort_by}&direction=-1&limit=20"
                )
                status, text = http_get(url, headers=self.headers)
                if status != 200:
                    continue
                try:
                    items = json.loads(text)
                except Exception:
                    continue

                for m in items:
                    mid = m.get("id", "")
                    if not mid or "/" not in mid or mid in seen_ids:
                        continue
                    seen_ids.add(mid)

                    if m.get("private") or m.get("disabled"):
                        rejected_spam += 1
                        continue

                    likes = int(m.get("likes") or 0)
                    downloads = int(m.get("downloads") or 0)
                    if likes < self.min_likes or downloads < self.min_downloads:
                        continue

                    org, repo_name = mid.split("/", 1)
                    low = mid.lower()
                    raw_tags = m.get("tags") or []
                    tag_blob = " ".join(str(t) for t in raw_tags)
                    if (
                        org.lower() in BLOCKED_ORGS
                        or any(b in low for b in BLOCKED_SUBSTRINGS)
                        or is_restricted_sector(f"{mid} {tag_blob}")
                    ):
                        rejected_spam += 1
                        continue

                    # Deduplicate against curated seed catalog
                    if low in seed_hf_ids or any(kw in low for kw in SEED_FAMILY_KEYWORDS):
                        rejected_duplicate += 1
                        continue

                    raw_candidates.append(
                        {
                            "hf_id": mid,
                            "org": org,
                            "repo_name": repo_name,
                            "pipe_tag": pipe_tag,
                            "default_cat": default_cat,
                            "default_saas": default_saas,
                            "likes": likes,
                            "downloads": downloads,
                            "tags": raw_tags,
                            "created_at": (m.get("createdAt") or "")[:10],
                        }
                    )

        # Rank candidates by combined community signal (likes + log downloads), cap max 2 per org+cat
        raw_candidates.sort(key=lambda x: (x["likes"] * 10 + x["downloads"] / 500.0), reverse=True)
        org_cat_counts: dict[tuple[str, str], int] = {}
        selected: list[dict[str, Any]] = []
        for c in raw_candidates:
            key = (c["org"].lower(), c["default_cat"])
            if org_cat_counts.get(key, 0) >= 2:
                rejected_duplicate += 1
                continue
            org_cat_counts[key] = org_cat_counts.get(key, 0) + 1
            selected.append(c)
            if len(selected) >= self.max_new_total:
                break

        newly_added = 0
        for c in selected:
            slug = self._slugify(c["repo_name"])
            if slug in seed_slugs:
                slug = self._slugify(f"{c['org']}-{c['repo_name']}")
            record = self._build_model_record(c, slug)
            if record is None:
                rejected_spam += 1
                continue
            prior = existing_discovered.get(slug)
            if prior is None:
                newly_added += 1
                record["first_seen_at"] = record["discovered_at"]
            else:
                orig_date = prior.get("first_seen_at") or prior.get("discovered_at") or record["discovered_at"]
                record["first_seen_at"] = orig_date
                record["discovered_at"] = orig_date
            record["last_seen_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
            existing_discovered[slug] = record

        discovered_list = sorted(
            existing_discovered.values(),
            key=lambda x: (x.get("hf_discovery_likes", 0), x.get("hf_discovery_downloads", 0)),
            reverse=True,
        )
        DISCOVERED_PATH.write_text(json.dumps(discovered_list, indent=2), encoding="utf-8")

        summary = {
            "scanned_unique_repos": len(seen_ids),
            "rejected_spam_or_repackage": rejected_spam,
            "rejected_duplicates": rejected_duplicate,
            "total_discovered_catalog": len(discovered_list),
            "newly_added_this_run": newly_added,
        }
        return discovered_list, summary

    def _build_model_record(self, c: dict[str, Any], slug: str) -> dict[str, Any] | None:
        hf_id = c["hf_id"]
        tags = [t.lower() for t in c["tags"]]

        # Fetch model metadata + README card (first 8KB) for ground-truth extraction
        detail_status, detail_txt = http_get(f"https://huggingface.co/api/models/{hf_id}", headers=self.headers, timeout=10)
        detail = json.loads(detail_txt) if detail_status == 200 else {}

        readme_status, readme_txt = http_get(f"https://huggingface.co/{hf_id}/raw/main/README.md", headers=self.headers, timeout=10)
        readme = readme_txt[:8000] if readme_status == 200 else ""
        readme_low = readme.lower()

        # Compliance gate: reject any healthcare/clinical/pharma/biotech fine-tune even if only mentioned in README
        if is_restricted_sector(f"{hf_id} {' '.join(tags)} {readme[:3000]}"):
            return None

        # 1. Refine category (e.g., distinguish Voice Cloning vs TTS)
        cat = c["default_cat"]
        if cat == "Text-to-Speech" and any(k in readme_low for k in ("voice cloning", "zero-shot", "clone voice", "reference audio")):
            cat = "Voice Cloning"
        elif cat == "Text-to-Speech" and any(k in readme_low for k in ("conversational speech", "speech-to-speech", "full-duplex")):
            cat = "Speech-to-Speech"
        elif cat == "Music & Audio Gen" and any(k in c["repo_name"].lower() for k in ("chattts", "tts")):
            cat = "Text-to-Speech"

        # 2. License & commercial trap classification
        raw_lic = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), "")
        code_lic, weights_lic, comm_status, geo_note, lic_notes = self._classify_license(raw_lic, readme_low, c["org"])
        # Official Hugging Face license source URL (prefer LICENSE file if present in siblings, else README.md)
        siblings = detail.get("siblings") or []
        lic_file = next(
            (s.get("rfilename") for s in siblings if isinstance(s, dict) and str(s.get("rfilename", "")).upper() in ("LICENSE", "LICENSE.MD", "LICENSE.TXT")),
            None,
        )
        license_source_url = (
            f"https://huggingface.co/{hf_id}/blob/main/{lic_file}"
            if lic_file
            else f"https://huggingface.co/{hf_id}/blob/main/README.md"
        )

        # 3. Verified parameter count -> VRAM & Mac RAM floor (NEVER invent/guess if absent!)
        params_b, params_source = self._extract_verified_params_billions(detail, c["repo_name"])
        if params_b is not None:
            min_vram, rec_vram, mac_ram, cloud_tier = self._estimate_hardware(params_b, cat)
            vram_verified = True
        else:
            min_vram, rec_vram, mac_ram, cloud_tier = None, None, None, "Not verified yet"
            vram_verified = False

        # 4. Extract GitHub repo & arXiv paper link from README (strictly rejecting 3rd-party framework links)
        gh_repo = self._extract_github_repo(readme, c["org"], c["repo_name"])
        arxiv_match = re.search(r"https?://arxiv\.org/(?:abs|pdf)/[0-9]{4}\.[0-9]{4,5}", readme)
        paper_url = arxiv_match.group(0) if arxiv_match else f"https://huggingface.co/{hf_id}"

        # 5. Clean 1-sentence summary
        summary = self._extract_summary(readme, c["repo_name"], c["org"], cat, params_b)

        # 6. Feature flags
        supports_comfyui = ("comfy" in readme_low) or (cat == "Video Generation")
        supports_streaming = any(k in readme_low or k in c["repo_name"].lower() for k in ("streaming", "realtime", "real-time", "low-latency"))
        supports_cloning = cat == "Voice Cloning" or ("voice clon" in readme_low)
        supports_synced_audio = (cat == "Video Generation") and any(k in readme_low for k in ("synchronized audio", "audio-video", "native audio", "joint audio"))

        lang_tags = [t for t in tags if len(t) == 2 and t.isalpha()]
        if "multilingual" in tags or "multilingual" in readme_low or len(lang_tags) >= 5:
            langs = f"Multilingual ({max(len(lang_tags), 10)}+ languages)" if lang_tags else "Multilingual"
        elif lang_tags:
            langs = ", ".join(t.upper() for t in lang_tags[:4])
        else:
            langs = "Not verified yet"

        pretty_name = self._prettify_name(c["repo_name"])
        today_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

        return {
            "slug": slug,
            "name": pretty_name,
            "organization": c["org"],
            "category": cat,
            "replaces_saas": c["default_saas"],
            "summary": summary,
            "github_repo": gh_repo,
            "huggingface_id": hf_id,
            "paper_url": paper_url,
            "release_date": c["created_at"] or today_iso,
            "code_license": code_lic,
            "weights_license": weights_lic,
            "commercial_status": comm_status,
            "geo_restrictions": geo_note,
            "license_notes": lic_notes,
            "license_source_url": license_source_url,
            "license_checked_at": today_iso,
            "min_vram_gb": min_vram,
            "recommended_vram_gb": rec_vram,
            "mac_ram_gb": mac_ram,
            "vram_verified": vram_verified,
            "vram_source": params_source,
            "cloud_gpu_tier": cloud_tier,
            "supports_comfyui": supports_comfyui,
            "supports_streaming": supports_streaming,
            "supports_cloning": supports_cloning,
            "supports_synced_audio": supports_synced_audio,
            "languages_count": langs,
            "auto_discovered": True,
            "discovered_at": today_iso,
            "estimated_params_b": params_b,
            "hf_discovery_likes": c["likes"],
            "hf_discovery_downloads": c["downloads"],
        }

    @staticmethod
    def _classify_license(raw_lic: str, readme_low: str, org: str) -> tuple[str, str, str, str, str]:
        lic = raw_lic.lower().strip()
        research_caveats = (
            "cc-by-nc",
            "non-commercial only",
            "research purposes only",
            "research only",
            "not intended for commercial",
            "intended for research",
            "for research use only",
        )
        if lic in ("mit", "apache-2.0", "bsd-3-clause", "bsd-2-clause", "cc-by-4.0"):
            spdx = lic.upper() if lic != "apache-2.0" else "Apache-2.0"
            if any(k in readme_low for k in research_caveats):
                return (
                    spdx,
                    "Mixed / Research or NC Caveat",
                    "needs_review",
                    "Review model card caveats",
                    f"NEEDS REVIEW: Model card contains research-only or non-commercial caveat language despite {spdx} metadata tag. Excluded from Commercial-Safe until verified.",
                )
            return (
                spdx,
                spdx,
                "commercial_safe",
                "None",
                f"Hugging Face metadata confirms permissive {spdx} license for code and model weights.",
            )

        if "nc" in lic or "non-commercial" in readme_low or "cc-by-nc" in readme_low:
            disp = raw_lic.upper() if raw_lic and raw_lic != "other" else "Non-Commercial / Research Only"
            return (
                "Not verified yet",
                disp,
                "split_non_commercial",
                "Non-commercial research only",
                f"Auto-audit flagged non-commercial language in the {org} model card. Commercial apps require a separate agreement.",
            )

        if any(k in readme_low for k in ("research purposes only", "research only", "for research use only")):
            disp = raw_lic if raw_lic and raw_lic != "other" else "Research Only (Check Card)"
            return (
                "Not verified yet",
                disp,
                "needs_review",
                "Research-only language detected",
                f"NEEDS REVIEW: Research-only language detected in the {org} model card. Verify official license file before commercial use.",
            )

        if any(k in readme_low for k in ("million", "revenue", "mau", "european union", "community license", "stability ai community")):
            disp = raw_lic if raw_lic and raw_lic != "other" else f"{org} Community License"
            geo = "Revenue / MAU or Territory Cap (see card)"
            if "european union" in readme_low or ("eu" in readme_low and "exclude" in readme_low):
                geo = "Territory / EU restrictions apply"
            return (
                "Not verified yet",
                disp,
                "geo_or_revenue_cap",
                geo,
                f"Custom community license detected ({disp}). Verify territory and revenue/MAU caps in the official LICENSE file.",
            )

        # Ambiguous, missing, openrail, or unspecified license -> ALWAYS Needs Review (never Commercial-Safe!)
        disp = raw_lic if raw_lic and raw_lic != "other" else "Not verified yet"
        return (
            disp,
            disp,
            "needs_review",
            "Ambiguous or missing license metadata",
            f"NEEDS REVIEW: No standard MIT/Apache-2.0/BSD/CC-BY-4.0 SPDX license was verified (raw tag: '{raw_lic or 'missing'}'). Excluded from Commercial-Safe.",
        )

    @staticmethod
    def _extract_verified_params_billions(detail: dict[str, Any], repo_name: str) -> tuple[float | None, str]:
        # 1. Exact safetensors parameter count from HF API if available
        st_total = (detail.get("safetensors") or {}).get("total")
        if isinstance(st_total, (int, float)) and st_total > 0:
            pb = round(st_total / 1e9, 2)
            return pb, f"Derived from safetensors ({pb}B params)"

        # 2. Explicit parameter token in official repo name (e.g., 14B, 1.7B, 0.6B, 500M)
        m_b = re.search(r"(?<![a-z0-9])(\d+(?:\.\d+)?)\s*b(?![a-z0-9])", repo_name.lower())
        if m_b:
            pb = float(m_b.group(1))
            return pb, f"Derived from model name ({pb}B params)"
        m_m = re.search(r"(?<![a-z0-9])(\d+(?:\.\d+)?)\s*m(?![a-z0-9])", repo_name.lower())
        if m_m:
            pb = round(float(m_m.group(1)) / 1000.0, 2)
            return pb, f"Derived from model name ({pb}B params)"

        # 3. Never guess VRAM when parameter count is unverified!
        return None, "Not verified yet"

    @staticmethod
    def _estimate_hardware(params_b: float, category: str) -> tuple[int, int, int, str]:
        """Deterministic VRAM & Apple Silicon unified RAM baseline from verified parameter count."""
        if category == "Video Generation":
            if params_b <= 2.5:
                return 8, 12, 16, "1x RTX 4060 / L4 (~$0.20/hr)"
            if params_b <= 6.0:
                return 12, 16, 24, "1x RTX 4070 / L4 (~$0.25/hr)"
            if params_b <= 15.0:
                return 16, 24, 32, "1x RTX 4090 / A100 (~$0.40/hr)"
            return 24, 48, 48, "1x A100 / H100 (~$1.10/hr)"

        # Audio / Speech / Music models
        if params_b <= 0.5:
            return 0, 4, 8, "CPU-ready ($0 local)"
        if params_b <= 1.2:
            return 4, 8, 16, "1x T4 / RTX 4060 (~$0.15/hr)"
        if params_b <= 3.5:
            return 8, 12, 16, "1x RTX 4060 / L4 (~$0.20/hr)"
        if params_b <= 8.0:
            return 12, 16, 24, "1x RTX 4070 / L4 (~$0.25/hr)"
        return 24, 32, 32, "1x RTX 4090 / A100 (~$0.40/hr)"

    @staticmethod
    def _extract_github_repo(readme: str, hf_org: str = "", repo_name: str = "") -> str | None:
        # Block third-party runtimes/frameworks/assets so we never attribute another project's stars to a model
        skip_prefixes = (
            "huggingface/", "pytorch/", "comfyanonymous/", "comfy-org/", "gradio-app/",
            "user-attachments/", "vllm-project/", "sgl-project/", "ggerganov/", "ggml-org/",
            "ml-explore/", "ollama/", "lmstudio-ai/", "tensorflow/", "jax-ml/", "onnx/",
        )
        org_tok = re.sub(r"[^a-z0-9]", "", hf_org.lower())[:5]
        name_tok = re.sub(r"[^a-z0-9]", "", repo_name.lower())[:5]
        matches = re.findall(r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", readme)
        for m in matches:
            clean = m.rstrip(".,);/").replace(".git", "")
            low = clean.lower()
            if any(low.startswith(p) for p in skip_prefixes):
                continue
            if any(bad in low for bad in ("/issues", "/pull", "/blob", "/tree", "/releases", "cookbook", "awesome-")):
                continue
            gh_org, gh_repo = low.split("/", 1)
            gh_org_norm = re.sub(r"[^a-z0-9]", "", gh_org)
            gh_repo_norm = re.sub(r"[^a-z0-9]", "", gh_repo)
            # Require either matching org prefix or matching model name token so unrelated links aren't attached
            if (org_tok and (org_tok in gh_org_norm or gh_org_norm in org_tok)) or (
                name_tok and name_tok in gh_repo_norm
            ):
                return clean
        return None

    @staticmethod
    def _extract_summary(readme: str, repo_name: str, org: str, cat: str, params_b: float | None) -> str:
        # Strip YAML frontmatter
        cleaned = re.sub(r"^---.*?---\s*", "", readme, flags=re.S)
        for para in re.split(r"\n\s*\n", cleaned):
            line = re.sub(r"\s+", " ", para).strip()
            if not line or line.startswith(("#", "!", "<", "[", "|", "```", ">")):
                continue
            # Strip inline markdown links/bold
            line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
            line = re.sub(r"[*_`]", "", line).strip()
            if len(line) >= 45 and not line.lower().startswith(("bib", "@article", "@misc", "pip install", "git clone")):
                return (line[:195].rsplit(" ", 1)[0] + "...") if len(line) > 195 else line
        if params_b is None:
            size_str = ""
        elif params_b >= 0.5:
            size_str = f" (~{params_b}B params)"
        else:
            size_str = f" (~{int(params_b * 1000)}M params)"
        return f"Open-weight {cat.lower()} model{size_str} released by {org} on Hugging Face for local and cloud deployment."

    @staticmethod
    def _slugify(text: str) -> str:
        s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
        return re.sub(r"-+", "-", s)[:48]

    @staticmethod
    def _prettify_name(repo_name: str) -> str:
        return repo_name.replace("_", " ").strip()


def main() -> int:
    agent = HuggingFaceDiscoveryAgent(min_likes=250, min_downloads=3000, max_new_total=34)
    discovered, summary = agent.discover()
    print(f"[{agent.NAME}] Discovery complete: {json.dumps(summary, indent=2)}")
    for idx, d in enumerate(discovered[:15], 1):
        print(
            f"  [{idx:02d}] {d['name']:<32} cat={d['category']:<18} "
            f"vram={d['min_vram_gb']:>2}GB status={d['commercial_status']:<20} "
            f"hf_dl={d['hf_discovery_downloads']:>9,}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
