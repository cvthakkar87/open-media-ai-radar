#!/usr/bin/env python3
"""
Open Voice & Video AI Radar — 5-Agent Autonomous Pipeline

Maps a 5-person autonomous intelligence company to 5 daily agents:
  0. HuggingFaceDiscoveryAgent  -> Autonomously discovers trending Voice, Video & Music models on HF
  1. MediaPaperScoutAgent       -> Pulls fresh TTS, Voice Cloning, STT & Video Gen papers from arXiv
  2. RepoHardwareLicenseAgent   -> Enriches seed + discovered models with live GitHub/HF stats & 6-device fit
  3. CentralAuthorityQAAgent    -> Audits split licenses, geo/revenue traps, staleness & HTTP health
  4. DashboardSynthesizerAgent  -> Saves SQLite history and publishes data/radar_data.json

Zero third-party Python dependencies required (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agents.hf_discovery import HuggingFaceDiscoveryAgent  # noqa: E402

SEED_PATH = ROOT_DIR / "seed_models.json"
DATA_DIR = ROOT_DIR / "data"
HISTORY_DIR = DATA_DIR / "history"
REPORTS_DIR = DATA_DIR / "reports"
OUTPUT_JSON = DATA_DIR / "radar_data.json"
SQLITE_DB = DATA_DIR / "radar.db"
SCHEMA_VERSION = 1

USER_AGENT = "OpenVoiceVideoAIRadar-Agent/0.2 (+https://voicevideoradar.com)"

HARDWARE_PROFILES = {
    "cpu": {"label": "CPU-Only Laptop (0 GB VRAM)", "vram_gb": 0, "is_mac": False},
    "mac16": {"label": "MacBook M1–M5 (16 GB RAM)", "mac_ram_gb": 16, "is_mac": True},
    "mac32": {"label": "Mac Studio / Pro (32 GB+ RAM)", "mac_ram_gb": 32, "is_mac": True},
    "rtx8": {"label": "Gaming PC (8 GB VRAM · RTX 4060)", "vram_gb": 8, "is_mac": False},
    "rtx16": {"label": "Creator PC (16 GB VRAM · RTX 4080)", "vram_gb": 16, "is_mac": False},
    "rtx24": {"label": "Pro GPU / Cloud (24 GB+ · RTX 4090)", "vram_gb": 24, "is_mac": False},
}


def http_get_text(url: str, headers: dict[str, str] | None = None, timeout: int = 15) -> tuple[int, str]:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, str(exc)
    except Exception as exc:
        return 0, str(exc)


def http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 12) -> tuple[int, Any]:
    hdrs = {"Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    status, text = http_get_text(url, headers=hdrs, timeout=timeout)
    if status == 200:
        try:
            return status, json.loads(text)
        except Exception as exc:
            return 0, {"error": str(exc)}
    return status, {"error": text}


# ---------------------------------------------------------------------------
# AGENT 1: arXiv Audio / Speech / Video Paper Scout
# ---------------------------------------------------------------------------
class MediaPaperScoutAgent:
    NAME = "Agent 1: Media Paper Scout"

    def run(self, max_results: int = 12) -> list[dict[str, Any]]:
        query = urllib.parse.quote(
            '(cat:cs.SD OR cat:eess.AS OR cat:cs.CV) AND (ti:"text-to-speech" OR ti:"voice cloning" OR ti:"speech recognition" OR ti:"video generation" OR ti:"audio-video")'
        )
        url = (
            f"http://export.arxiv.org/api/query?"
            f"search_query={query}&start=0&max_results={max_results}"
            f"&sortBy=submittedDate&sortOrder=descending"
        )
        status, xml_text = http_get_text(url, timeout=18)
        papers: list[dict[str, Any]] = []
        if status != 200:
            return papers

        try:
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            root = ET.fromstring(xml_text)
            for entry in root.findall("atom:entry", ns):
                title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ns) or "")).strip()
                summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", ns) or "")).strip()
                paper_id = (entry.findtext("atom:id", "", ns) or "").strip()
                published = (entry.findtext("atom:published", "", ns) or "")[:10]
                authors = [
                    (a.findtext("atom:name", "", ns) or "").strip()
                    for a in entry.findall("atom:author", ns)
                ]
                author_str = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
                gh_match = re.search(r"https?://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", summary)
                papers.append(
                    {
                        "external_id": paper_id,
                        "title": title,
                        "authors": author_str or "Unknown authors",
                        "source": "arXiv · Audio & Video AI",
                        "published_date": published,
                        "paper_url": paper_id.replace("http://", "https://"),
                        "detected_code_url": gh_match.group(0).rstrip(".,);") if gh_match else None,
                        "detected_category": self._classify(f"{title} {summary}"),
                        "abstract_snippet": (summary[:220] + "...") if len(summary) > 220 else summary,
                    }
                )
        except Exception:
            return papers

        papers.sort(key=lambda x: (x["detected_code_url"] is not None, x["published_date"]), reverse=True)
        return papers[:10]

    @staticmethod
    def _classify(text: str) -> str:
        low = text.lower()
        if any(k in low for k in ("video generation", "text-to-video", "image-to-video", "audio-video")):
            return "Video Generation"
        if any(k in low for k in ("voice cloning", "zero-shot tts")):
            return "Voice Cloning"
        if any(k in low for k in ("speech recognition", "asr", "transcription")):
            return "Speech-to-Text"
        if any(k in low for k in ("speech-to-speech", "full-duplex")):
            return "Speech-to-Speech"
        return "Text-to-Speech"


# ---------------------------------------------------------------------------
# AGENT 2: Repo, Hardware-Fit & License Analyst
# ---------------------------------------------------------------------------
class RepoHardwareLicenseAgent:
    NAME = "Agent 2: Repo & Hardware Analyst"

    def __init__(self) -> None:
        self.gh_headers: dict[str, str] = {}
        self.has_gh_token = bool(os.getenv("GITHUB_TOKEN"))
        if self.has_gh_token:
            self.gh_headers["Authorization"] = f"Bearer {os.getenv('GITHUB_TOKEN')}"

        self.hf_headers: dict[str, str] = {}
        if os.getenv("HF_TOKEN"):
            self.hf_headers["Authorization"] = f"Bearer {os.getenv('HF_TOKEN')}"

        self.gh_rate_limited = False
        self.prior_cache = self._load_prior_snapshots()

    @staticmethod
    def _load_prior_snapshots() -> dict[str, dict[str, Any]]:
        cache: dict[str, dict[str, Any]] = {}
        # 1. Prefer append-only monthly JSONL archives (tracked cleanly in Git)
        if HISTORY_DIR.exists():
            for path in sorted(HISTORY_DIR.glob("snapshots-*.jsonl")):
                try:
                    for line in path.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        row = json.loads(line)
                        slug = row.get("slug")
                        if not slug:
                            continue
                        cache[slug] = {
                            "date": row.get("date"),
                            "stars": int(row.get("stars") or 0),
                            "forks": int(row.get("forks") or 0),
                            "hf_downloads": int(row.get("hf_downloads_30d") or 0),
                            "hf_likes": int(row.get("hf_likes") or 0),
                            "momentum_score": float(row.get("momentum_score") or 0.0),
                            "commercial_status": row.get("commercial_status"),
                            "weights_license": row.get("weights_license"),
                            "min_vram_gb": row.get("min_vram_gb"),
                            "archived": bool(row.get("archived", False)),
                        }
                except Exception:
                    continue
        if cache:
            return cache

        # 2. Fallback to local SQLite cache if JSONL history not initialized yet
        if not SQLITE_DB.exists():
            return {}
        try:
            conn = sqlite3.connect(SQLITE_DB)
            rows = conn.execute(
                "SELECT slug, stars, forks, hf_downloads, momentum_score FROM daily_snapshots ORDER BY snapshot_date DESC"
            ).fetchall()
            conn.close()
            for slug, stars, forks, hf_dl, mom in rows:
                if slug not in cache:
                    cache[slug] = {
                        "stars": int(stars or 0),
                        "forks": int(forks or 0),
                        "hf_downloads": int(hf_dl or 0),
                        "momentum_score": float(mom or 0.0),
                    }
            return cache
        except Exception:
            return {}

    def enrich_model(self, seed: dict[str, Any]) -> dict[str, Any]:
        record = dict(seed)
        repo = seed.get("github_repo")
        hf_id = seed.get("huggingface_id")
        prior = self.prior_cache.get(seed["slug"])

        live_gh: dict[str, Any] = {
            "http_status": None,
            "stars": 0,
            "forks": 0,
            "open_issues": 0,
            "pushed_at": None,
            "archived": False,
            "detected_spdx": None,
            "html_url": f"https://github.com/{repo}" if repo else None,
            "used_cache_fallback": False,
        }

        if repo:
            # Respect GitHub rate limit gracefully when running unauthenticated
            if self.gh_rate_limited and prior and prior["stars"] > 0:
                live_gh["http_status"] = 200
                live_gh["stars"] = prior["stars"]
                live_gh["forks"] = prior["forks"]
                live_gh["used_cache_fallback"] = True
            elif not self.gh_rate_limited:
                status, data = http_get_json(f"https://api.github.com/repos/{repo}", headers=self.gh_headers)
                live_gh["http_status"] = status
                if status == 200 and isinstance(data, dict):
                    live_gh["stars"] = int(data.get("stargazers_count") or 0)
                    live_gh["forks"] = int(data.get("forks_count") or 0)
                    live_gh["open_issues"] = int(data.get("open_issues_count") or 0)
                    live_gh["pushed_at"] = data.get("pushed_at")
                    live_gh["archived"] = bool(data.get("archived"))
                    lic = data.get("license") or {}
                    live_gh["detected_spdx"] = lic.get("spdx_id")
                    live_gh["html_url"] = data.get("html_url") or live_gh["html_url"]
                else:
                    if status == 403:
                        self.gh_rate_limited = True
                    if prior and prior["stars"] > 0:
                        live_gh["stars"] = prior["stars"]
                        live_gh["forks"] = prior["forks"]
                        live_gh["used_cache_fallback"] = True

        live_hf: dict[str, Any] = {
            "http_status": None,
            "downloads_30d": int(seed.get("hf_discovery_downloads") or 0),
            "likes": int(seed.get("hf_discovery_likes") or 0),
            "url": f"https://huggingface.co/{hf_id}" if hf_id else None,
        }

        if hf_id:
            status, data = http_get_json(f"https://huggingface.co/api/models/{hf_id}", headers=self.hf_headers)
            live_hf["http_status"] = status
            if status == 200 and isinstance(data, dict):
                live_hf["downloads_30d"] = int(data.get("downloads") or live_hf["downloads_30d"])
                live_hf["likes"] = int(data.get("likes") or live_hf["likes"])
                if not live_gh["pushed_at"] and data.get("lastModified"):
                    live_gh["pushed_at"] = data.get("lastModified")
            elif prior and prior["hf_downloads"] > 0:
                live_hf["downloads_30d"] = prior["hf_downloads"]

        live_gh["verified"] = bool(repo and (live_gh["http_status"] == 200 or live_gh["used_cache_fallback"]))
        live_hf["verified"] = bool(hf_id and (live_hf["http_status"] == 200 or live_hf["downloads_30d"] > 0))

        days_since_push = self._days_since(live_gh["pushed_at"])
        momentum = self._compute_momentum(
            stars=live_gh["stars"],
            forks=live_gh["forks"],
            hf_downloads=live_hf["downloads_30d"],
            hf_likes=live_hf["likes"],
            days_since_push=days_since_push,
        )
        if live_gh["used_cache_fallback"] and prior and prior["momentum_score"] > momentum:
            momentum = prior["momentum_score"]

        min_v = seed.get("min_vram_gb")
        rec_v = seed.get("recommended_vram_gb")
        mac_r = seed.get("mac_ram_gb")
        vram_verified = bool(
            seed.get("vram_verified", not seed.get("auto_discovered"))
            and isinstance(min_v, int)
            and isinstance(rec_v, int)
            and isinstance(mac_r, int)
        )
        record["vram_verified"] = vram_verified
        record.setdefault("vram_source", "Curated spec" if not seed.get("auto_discovered") else "Not verified yet")
        if not vram_verified:
            record["min_vram_gb"] = None
            record["recommended_vram_gb"] = None
            record["mac_ram_gb"] = None

        record["hardware_fit"] = self._compute_hardware_fit(
            min_vram=record["min_vram_gb"],
            rec_vram=record["recommended_vram_gb"],
            mac_ram=record["mac_ram_gb"],
        )
        record["live_metrics"] = {
            "github": live_gh,
            "huggingface": live_hf,
            "days_since_push": days_since_push,
            "momentum_score": momentum,
            "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        return record

    @staticmethod
    def _compute_hardware_fit(min_vram: int | None, rec_vram: int | None, mac_ram: int | None) -> dict[str, str]:
        if min_vram is None or rec_vram is None or mac_ram is None:
            return {key: "unknown" for key in HARDWARE_PROFILES}
        fit: dict[str, str] = {}
        for key, prof in HARDWARE_PROFILES.items():
            if prof["is_mac"]:
                ram = prof["mac_ram_gb"]
                if ram >= mac_ram + 8 or (mac_ram <= 8 and ram >= 16):
                    fit[key] = "smooth"
                elif ram >= mac_ram:
                    fit[key] = "tight"
                else:
                    fit[key] = "cloud"
            else:
                vram = prof["vram_gb"]
                if vram >= rec_vram and (vram > 0 or min_vram == 0):
                    fit[key] = "smooth"
                elif vram >= min_vram:
                    fit[key] = "tight"
                else:
                    fit[key] = "cloud"
        return fit

    @staticmethod
    def _days_since(iso_str: str | None) -> int | None:
        if not iso_str:
            return None
        try:
            parsed = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
            return max(0, (dt.datetime.now(dt.timezone.utc) - parsed).days)
        except Exception:
            return None

    @staticmethod
    def _compute_momentum(stars: int, forks: int, hf_downloads: int, hf_likes: int, days_since_push: int | None) -> float:
        # Balanced adoption score supporting both GitHub-primary and Hugging-Face-primary models
        gh_pts = min(46.0, math.log10(max(1, stars)) * 10.2) if stars > 0 else 0.0
        fork_pts = min(12.0, math.log10(max(1, forks)) * 3.2) if forks > 0 else 0.0
        hf_dl_pts = min(38.0, math.log10(max(1, hf_downloads)) * 5.2) if hf_downloads > 0 else 0.0
        hf_like_pts = min(22.0, math.log10(max(1, hf_likes)) * 5.5) if hf_likes > 0 else 0.0

        # Use best adoption blend so HF-native models (like LTX-2.5 or OmniVoice) rank fairly
        adoption = max(gh_pts + fork_pts + (hf_dl_pts * 0.55), hf_dl_pts + hf_like_pts + (gh_pts * 0.45))

        if days_since_push is None:
            rec_pts = 8.0
        elif days_since_push <= 14:
            rec_pts = 18.0
        elif days_since_push <= 45:
            rec_pts = 14.0
        elif days_since_push <= 120:
            rec_pts = 10.0
        elif days_since_push <= 365:
            rec_pts = 6.0
        else:
            rec_pts = 2.0
        return round(min(100.0, adoption + rec_pts), 1)


# ---------------------------------------------------------------------------
# AGENT 3: Central Authority QA Gatekeeper & Family Deduplicator
# ---------------------------------------------------------------------------
PERMISSIVE_SPDX = {
    "mit",
    "apache-2.0",
    "bsd-3-clause",
    "bsd-2-clause",
    "cc-by-4.0",
    "apache-2.0 / mit",
}

# Explicit near-duplicate variant -> canonical parent family mapping
EXPLICIT_VARIANT_PARENT = {
    "wan2-1-t2v-14b": "wan-2-2",
    "wan2-2-ti2v-5b": "wan-2-2",
    "ltx-2-3": "ltx-video",
    "ltx-2-5": "ltx-video",
    "s2-pro": "fish-speech",
    "whisper-large-v3": "whisper-large-v3-turbo",
    "parakeet-tdt-0-6b-v2": "parakeet-tdt-0-6b-v3",
    "cohere-transcribe-03-2026": "cohere-transcribe-2-0",
    "speaker-diarization-community-1": "speaker-diarization-3-1",
    "stable-video-diffusion-img2vid": "stable-video-diffusion-img2vid-xt",
    "vibevoice-realtime-0-5b": "vibevoice-1-5b",
}


class CentralAuthorityQAAgent:
    NAME = "Agent 3: Central Authority QA"

    @staticmethod
    def _resolve_license_source_url(m: dict[str, Any]) -> str | None:
        existing = (m.get("license_source_url") or "").strip()
        if existing.startswith("https://"):
            return existing
        hf_id = m.get("huggingface_id")
        gh_repo = m.get("github_repo")
        if hf_id:
            return f"https://huggingface.co/{hf_id}/blob/main/README.md"
        if gh_repo:
            return f"https://github.com/{gh_repo}/blob/HEAD/LICENSE"
        return None

    @staticmethod
    def _is_standard_permissive(lic: str | None) -> bool:
        if not lic:
            return False
        norm = lic.strip().lower()
        return norm in PERMISSIVE_SPDX

    def audit(self, run_id: str, enriched: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        approved: list[dict[str, Any]] = []
        logs: list[dict[str, Any]] = []
        today_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

        for m in enriched:
            checks_passed = 0
            checks_failed = 0
            notes: list[str] = []

            gh = m["live_metrics"]["github"]
            hf = m["live_metrics"]["huggingface"]
            days = m["live_metrics"]["days_since_push"]

            # Always attach verified official license source URL and check date
            lic_url = self._resolve_license_source_url(m)
            m["license_source_url"] = lic_url
            m["license_checked_at"] = today_iso

            # Check 1: At least one primary source verified live (GitHub OR Hugging Face)
            gh_ok = gh["http_status"] == 200 or gh.get("used_cache_fallback")
            hf_ok = hf["http_status"] == 200 or hf["downloads_30d"] > 0
            if gh_ok or hf_ok:
                checks_passed += 1
                if gh["stars"] > 0:
                    notes.append(f"GitHub {gh['stars']:,}★")
                if hf["downloads_30d"] > 0:
                    notes.append(f"HF {hf['downloads_30d']:,} dl/30d")
                if hf["likes"] > 0 and gh["stars"] == 0:
                    notes.append(f"HF {hf['likes']:,} likes")
            else:
                checks_failed += 1
                notes.append("No reachable GitHub or HF source")

            # Check 2: Strict License Safety Guardrail (NEVER label ambiguous/conflicting/missing as commercial_safe)
            code_lic = (m.get("code_license") or "").strip()
            weights_lic = (m.get("weights_license") or "").strip()
            geo = (m.get("geo_restrictions") or "None").strip()
            lic_notes_low = (m.get("license_notes") or "").lower()
            detected_spdx = (gh.get("detected_spdx") or "").strip()

            downgrade_reasons: list[str] = []
            if m.get("commercial_status") == "commercial_safe":
                if not lic_url:
                    downgrade_reasons.append("missing official LICENSE source URL")
                if not self._is_standard_permissive(code_lic):
                    downgrade_reasons.append(f"non-standard/ambiguous code license ({code_lic or 'missing'})")
                if not self._is_standard_permissive(weights_lic):
                    downgrade_reasons.append(f"non-standard/ambiguous weights license ({weights_lic or 'missing'})")
                if geo.lower() not in ("none", ""):
                    downgrade_reasons.append(f"geo/term restriction present ({geo})")
                if any(k in lic_notes_low for k in ("non-commercial", "research only", "community license", "needs review", "nc-4.0")):
                    downgrade_reasons.append("caveat language found in license notes")
                if detected_spdx and detected_spdx not in ("NOASSERTION", "NONE") and not self._is_standard_permissive(detected_spdx):
                    downgrade_reasons.append(f"GitHub SPDX conflict ({detected_spdx})")

                if downgrade_reasons:
                    m["commercial_status"] = "needs_review"
                    reason_str = "; ".join(downgrade_reasons)
                    m["license_notes"] = (
                        f"NEEDS REVIEW: Automatically downgraded from Commercial-Safe ({reason_str}). "
                        f"Verify official LICENSE file before commercial use."
                    )
                    notes.append(f"Downgraded -> Needs Review ({reason_str})")

            # Also ensure any vague Custom / Unspecified / openrail status is normalized to needs_review
            if m.get("commercial_status") == "geo_or_revenue_cap":
                if weights_lic.lower() in ("custom / unspecified", "not verified yet", "openrail", "other", ""):
                    m["commercial_status"] = "needs_review"
                    notes.append("Normalized unspecified/openrail license -> Needs Review")

            if m.get("commercial_status") not in (
                "commercial_safe",
                "geo_or_revenue_cap",
                "needs_review",
                "split_non_commercial",
                "archived_non_commercial",
            ):
                m["commercial_status"] = "needs_review"
                notes.append("Normalized unrecognized commercial_status -> Needs Review")

            if code_lic and weights_lic and lic_url:
                checks_passed += 1
            else:
                checks_failed += 1

            # Check 3: Hardware VRAM bounds valid (either verified non-negative int OR explicitly None/unverified)
            min_v = m.get("min_vram_gb")
            if min_v is None or (isinstance(min_v, int) and min_v >= 0):
                checks_passed += 1
            else:
                checks_failed += 1

            # Check 4: Provenance tag
            if m.get("auto_discovered"):
                notes.append("Auto-discovered via HF")
            if detected_spdx and detected_spdx not in ("NOASSERTION", "NONE"):
                notes.append(f"SPDX={detected_spdx}")
            checks_passed += 1

            verdict = "APPROVED"
            if checks_failed >= 2:
                verdict = "REJECTED_UNVERIFIED"
            elif m["commercial_status"] == "needs_review":
                verdict = "NEEDS_REVIEW"
                notes.append("Excluded from Commercial-Safe filter")
            elif m["commercial_status"] in ("split_non_commercial", "archived_non_commercial"):
                verdict = "FLAGGED_LICENSE_TRAP"
                notes.append("Non-commercial weights warning attached")
            elif m["commercial_status"] == "geo_or_revenue_cap":
                verdict = "FLAGGED_GEO_OR_REV_CAP"
                notes.append(f"Terms: {m.get('geo_restrictions', 'Commercial cap')}")
            elif gh.get("archived") or (days is not None and days > 365 and not m.get("auto_discovered")):
                verdict = "WARNING_STALE"
                notes.append(f"Inactive ({days}d since push)")

            entry = {
                "run_id": run_id,
                "entity_slug": m["slug"],
                "entity_name": m["name"],
                "auto_discovered": bool(m.get("auto_discovered")),
                "verdict": verdict,
                "checks_passed": checks_passed,
                "checks_failed": checks_failed,
                "evidence_summary": " · ".join(notes),
                "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            }
            logs.append(entry)
            m["qa_verdict"] = verdict
            m["qa_evidence"] = entry["evidence_summary"]

            if verdict != "REJECTED_UNVERIFIED":
                approved.append(m)

        return approved, logs

    @staticmethod
    def group_model_families(models: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        """Merges near-duplicate checkpoints/variants into 1 canonical family entry with variants listed inside."""
        by_slug = {m["slug"]: m for m in models}
        children_by_parent: dict[str, list[dict[str, Any]]] = {}
        absorbed_slugs: set[str] = set()

        # 1. Explicit known variant -> parent mapping
        for var_slug, parent_slug in EXPLICIT_VARIANT_PARENT.items():
            if var_slug in by_slug and parent_slug in by_slug and var_slug != parent_slug:
                children_by_parent.setdefault(parent_slug, []).append(by_slug[var_slug])
                absorbed_slugs.add(var_slug)

        # 2. Automatic version/size variant grouping for future HF discoveries (same org + same category + shared root)
        remaining = [m for m in models if m["slug"] not in absorbed_slugs]
        by_root: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for m in remaining:
            # Strip trailing version/size tokens like -v2, -v3, -1-5b, -0-5b, -14b, -5b, -turbo, -xt, -2026
            root = re.sub(
                r"(-(v\d+(\.\d+)?|\d+(\-\d+)?[bm]|turbo|xt|realtime|base|flash|pro|mini|large|small|\d{2}-\d{4}))+$",
                "",
                m["slug"],
            )
            org_key = re.sub(r"[^a-z0-9]", "", (m.get("organization") or "").lower())[:8]
            if len(root) >= 4:
                by_root.setdefault((org_key, m["category"], root), []).append(m)

        for group in by_root.values():
            if len(group) <= 1:
                continue
            # Prefer curated seed, else highest momentum + downloads
            group_sorted = sorted(
                group,
                key=lambda x: (
                    not bool(x.get("auto_discovered")),
                    x["live_metrics"]["momentum_score"],
                    x["live_metrics"]["huggingface"]["downloads_30d"],
                ),
                reverse=True,
            )
            parent = group_sorted[0]
            for child in group_sorted[1:]:
                if child["slug"] not in absorbed_slugs:
                    children_by_parent.setdefault(parent["slug"], []).append(child)
                    absorbed_slugs.add(child["slug"])

        canonical: list[dict[str, Any]] = []
        for m in models:
            if m["slug"] in absorbed_slugs:
                continue
            rec = dict(m)
            variants = children_by_parent.get(m["slug"], [])
            rec["variants"] = [
                {
                    "slug": v["slug"],
                    "name": v["name"],
                    "huggingface_id": v.get("huggingface_id"),
                    "github_repo": v.get("github_repo"),
                    "commercial_status": v["commercial_status"],
                    "code_license": v["code_license"],
                    "weights_license": v["weights_license"],
                    "license_source_url": v.get("license_source_url"),
                    "license_checked_at": v.get("license_checked_at"),
                    "min_vram_gb": v.get("min_vram_gb"),
                    "recommended_vram_gb": v.get("recommended_vram_gb"),
                    "mac_ram_gb": v.get("mac_ram_gb"),
                    "vram_verified": v.get("vram_verified", False),
                    "downloads_30d": v["live_metrics"]["huggingface"]["downloads_30d"],
                    "stars": v["live_metrics"]["github"]["stars"],
                }
                for v in sorted(variants, key=lambda x: x["live_metrics"]["huggingface"]["downloads_30d"], reverse=True)
            ]
            canonical.append(rec)

        return canonical, len(absorbed_slugs)


# ---------------------------------------------------------------------------
# AGENT 4: Dashboard & Catalog Synthesizer
# ---------------------------------------------------------------------------
class DashboardSynthesizerAgent:
    NAME = "Agent 4: Dashboard Synthesizer"

    def publish(
        self,
        run_id: str,
        all_approved: list[dict[str, Any]],
        canonical_models: list[dict[str, Any]],
        merged_variants_count: int,
        papers: list[dict[str, Any]],
        audit_logs: list[dict[str, Any]],
        discovery_summary: dict[str, Any],
        source_health: dict[str, Any],
    ) -> dict[str, Any]:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)

        models_sorted = sorted(
            canonical_models,
            key=lambda x: (
                x["live_metrics"]["momentum_score"],
                x["live_metrics"]["huggingface"]["downloads_30d"],
                x["live_metrics"]["github"]["stars"],
            ),
            reverse=True,
        )

        total_stars = sum(m["live_metrics"]["github"]["stars"] for m in models_sorted)
        total_hf_dl = sum(m["live_metrics"]["huggingface"]["downloads_30d"] for m in models_sorted)
        commercial_safe = sum(1 for m in models_sorted if m["commercial_status"] == "commercial_safe")
        geo_rev_cap = sum(1 for m in models_sorted if m["commercial_status"] == "geo_or_revenue_cap")
        needs_review = sum(1 for m in models_sorted if m["commercial_status"] == "needs_review")
        nc_traps = sum(
            1 for m in models_sorted if m["commercial_status"] in ("split_non_commercial", "archived_non_commercial")
        )
        auto_count = sum(1 for m in models_sorted if m.get("auto_discovered"))
        comfy_ready = sum(1 for m in models_sorted if m.get("supports_comfyui"))
        consumer_16gb = sum(
            1 for m in models_sorted if m.get("min_vram_gb") is not None and m["min_vram_gb"] <= 16
        )

        payload = {
            "meta": {
                "project": "Open Voice & Video AI Radar",
                "run_id": run_id,
                "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "disclaimer": (
                    "Automated index of public open-source Voice (TTS/STT/Cloning), Video, and Music AI repositories "
                    "(Hugging Face, GitHub, arXiv). License summaries are for informational convenience—always verify "
                    "official repository LICENSE files before commercial distribution."
                ),
            },
            "discovery_summary": discovery_summary,
            "data_source_health": source_health,
            "stats": {
                "total_models": len(models_sorted),
                "total_audited_entries": len(all_approved),
                "merged_variants_count": merged_variants_count,
                "curated_seed_count": len(models_sorted) - auto_count,
                "auto_discovered_count": auto_count,
                "total_github_stars": total_stars,
                "total_hf_downloads_30d": total_hf_dl,
                "commercial_safe_count": commercial_safe,
                "needs_review_count": needs_review,
                "geo_or_rev_cap_count": geo_rev_cap,
                "non_commercial_trap_count": nc_traps,
                "comfyui_ready_count": comfy_ready,
                "consumer_16gb_count": consumer_16gb,
                "fresh_papers_count": len(papers),
            },
            "agent_status": [
                {
                    "agent": HuggingFaceDiscoveryAgent.NAME,
                    "role": "Autonomously discovers trending Voice, Video & Music models on HF",
                    "sources": "Hugging Face Hub API + Model Cards",
                    "output": f"{discovery_summary['total_discovered_catalog']} discovered · {discovery_summary['rejected_spam_or_repackage']} spam/GGUF/restricted blocked",
                    "status": "healthy" if source_health["huggingface_ok"] else "degraded",
                },
                {
                    "agent": MediaPaperScoutAgent.NAME,
                    "role": "Scouts fresh TTS, Voice Cloning, STT & Video Gen papers daily",
                    "sources": "arXiv API (cs.SD · eess.AS · cs.CV)",
                    "output": f"{len(papers)} recent papers indexed",
                    "status": "healthy" if source_health["arxiv_ok"] else "degraded",
                },
                {
                    "agent": RepoHardwareLicenseAgent.NAME,
                    "role": "Enriches seed + discovered models with live stats & 6-device fit",
                    "sources": "GitHub API · Hugging Face API",
                    "output": f"{len(models_sorted)} families ({merged_variants_count} merged variants) · {total_hf_dl:,} HF dl/30d",
                    "status": "healthy" if (source_health["github_ok"] and source_health["huggingface_ok"]) else "degraded",
                },
                {
                    "agent": CentralAuthorityQAAgent.NAME,
                    "role": "Enforces strict license safety, flags Needs Review & groups model families",
                    "sources": "Deterministic + Model-Card Gate",
                    "output": f"{len(all_approved)}/{len(audit_logs)} passed · {needs_review} Needs Review · {nc_traps + geo_rev_cap} license alerts",
                    "status": "healthy",
                },
                {
                    "agent": self.NAME,
                    "role": "Logs append-only history & publishes verified radar_data.json",
                    "sources": "Append-Only JSONL History · Static SEO Builder",
                    "output": "Published radar_data.json",
                    "status": "healthy",
                },
            ],
            "models": models_sorted,
            "papers": papers,
            "qa_audit_log": audit_logs,
        }

        prior_snapshots = RepoHardwareLicenseAgent._load_prior_snapshots()
        # Run anomaly guard against full approved catalog (apples-to-apples with historical snapshots)
        self._check_anomaly_guard(all_approved, prior_snapshots)

        OUTPUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        archive_meta = self._append_history_archives(all_approved, papers, prior_snapshots)
        self._save_sqlite(all_approved)

        # Save structured run metadata for post-build verification and exception-only alerts
        needs_review_list = [
            {
                "slug": m["slug"],
                "name": m["name"],
                "code_license": m["code_license"],
                "weights_license": m["weights_license"],
                "reason": m.get("license_notes", ""),
                "license_source_url": m.get("license_source_url"),
            }
            for m in models_sorted
            if m["commercial_status"] == "needs_review"
        ]
        run_meta = {
            "run_id": run_id,
            "date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
            "generated_at": payload["meta"]["generated_at"],
            "stats": payload["stats"],
            "data_source_health": source_health,
            "new_events": archive_meta["events_logged"],
            "new_papers_archived": archive_meta["new_papers_archived"],
            "needs_review_models": needs_review_list,
        }
        (REPORTS_DIR / "latest_run_meta.json").write_text(json.dumps(run_meta, indent=2), encoding="utf-8")
        return payload

    @staticmethod
    def _check_anomaly_guard(models: list[dict[str, Any]], prior: dict[str, dict[str, Any]]) -> None:
        """Circuit breaker: aborts before corrupting history if an API outage wipes >25% of models or >30% of metrics."""
        if len(prior) < 10:
            return
        if len(models) < int(len(prior) * 0.75):
            raise RuntimeError(
                f"Anomaly guard tripped: model count dropped from {len(prior)} to {len(models)} (>25% drop)."
            )
        by_slug = {m["slug"]: m for m in models}
        had_signal = 0
        dropped_to_zero = 0
        for slug, prev in prior.items():
            if prev.get("stars", 0) > 0 or prev.get("hf_downloads", 0) > 0:
                had_signal += 1
                cur = by_slug.get(slug)
                if cur is None:
                    continue
                gh = cur["live_metrics"]["github"]
                hf = cur["live_metrics"]["huggingface"]
                if gh["stars"] == 0 and hf["downloads_30d"] == 0:
                    dropped_to_zero += 1
        if had_signal >= 10 and (dropped_to_zero / had_signal) > 0.30:
            raise RuntimeError(
                f"Anomaly guard tripped: {dropped_to_zero}/{had_signal} active models dropped to 0 metrics."
            )

    @staticmethod
    def _append_history_archives(
        models: list[dict[str, Any]],
        papers: list[dict[str, Any]],
        prior: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """Writes tiny Git-friendly append-only JSONL files: monthly snapshots, change_events, and permanent papers."""
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        now = dt.datetime.now(dt.timezone.utc)
        today = now.strftime("%Y-%m-%d")
        month_file = HISTORY_DIR / f"snapshots-{now.strftime('%Y-%m')}.jsonl"

        # 1. Upsert today's model snapshots cleanly (idempotent if re-run same day)
        existing_rows: dict[tuple[str, str], dict[str, Any]] = {}
        if month_file.exists():
            for line in month_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                existing_rows[(rec["date"], rec["slug"])] = rec

        for m in models:
            gh = m["live_metrics"]["github"]
            hf = m["live_metrics"]["huggingface"]
            if gh["stars"] == 0 and hf["downloads_30d"] == 0:
                continue
            existing_rows[(today, m["slug"])] = {
                "schema_version": SCHEMA_VERSION,
                "date": today,
                "slug": m["slug"],
                "category": m["category"],
                "stars": gh["stars"],
                "forks": gh["forks"],
                "open_issues": gh.get("open_issues", 0),
                "hf_downloads_30d": hf["downloads_30d"],
                "hf_likes": hf["likes"],
                "momentum_score": m["live_metrics"]["momentum_score"],
                "commercial_status": m["commercial_status"],
                "weights_license": m["weights_license"],
                "license_source_url": m.get("license_source_url"),
                "min_vram_gb": m.get("min_vram_gb"),
                "archived": bool(gh.get("archived", False)),
                "pushed_at": gh.get("pushed_at"),
                "qa_verdict": m["qa_verdict"],
            }

        ordered_snaps = sorted(existing_rows.values(), key=lambda r: (r["date"], r["slug"]))
        month_file.write_text(
            "\n".join(json.dumps(r, separators=(",", ":")) for r in ordered_snaps) + "\n",
            encoding="utf-8",
        )

        # 2. Detect & log high-value state changes (license flips, VRAM drops, archiving, new models)
        events_file = HISTORY_DIR / "change_events.jsonl"
        existing_event_keys: set[tuple[str, str, str]] = set()
        if events_file.exists():
            for line in events_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    ev = json.loads(line)
                    existing_event_keys.add((ev.get("date", ""), ev.get("slug", ""), ev.get("event_type", "")))

        new_events: list[dict[str, Any]] = []
        if prior:
            tracked_fields = [
                ("commercial_status", "commercial_status_changed"),
                ("weights_license", "weights_license_changed"),
                ("min_vram_gb", "min_vram_changed"),
                ("archived", "repo_archived_changed"),
            ]
            for m in models:
                slug = m["slug"]
                prev = prior.get(slug)
                if prev is None:
                    key = (today, slug, "model_added")
                    if key not in existing_event_keys:
                        new_events.append(
                            {
                                "schema_version": SCHEMA_VERSION,
                                "date": today,
                                "slug": slug,
                                "name": m["name"],
                                "event_type": "model_added",
                                "category": m["category"],
                                "commercial_status": m["commercial_status"],
                                "min_vram_gb": m.get("min_vram_gb"),
                                "license_source_url": m.get("license_source_url"),
                            }
                        )
                        existing_event_keys.add(key)
                    continue

                cur_vals = {
                    "commercial_status": m["commercial_status"],
                    "weights_license": m["weights_license"],
                    "min_vram_gb": m.get("min_vram_gb"),
                    "archived": bool(m["live_metrics"]["github"].get("archived", False)),
                }
                for field, ev_type in tracked_fields:
                    old_v = prev.get(field)
                    new_v = cur_vals[field]
                    if old_v is not None and old_v != new_v:
                        key = (today, slug, ev_type)
                        if key not in existing_event_keys:
                            new_events.append(
                                {
                                    "schema_version": SCHEMA_VERSION,
                                    "date": today,
                                    "slug": slug,
                                    "name": m["name"],
                                    "event_type": ev_type,
                                    "old_value": old_v,
                                    "new_value": new_v,
                                    "license_source_url": m.get("license_source_url"),
                                }
                            )
                            existing_event_keys.add(key)

        if new_events:
            with events_file.open("a", encoding="utf-8") as fh:
                for ev in new_events:
                    fh.write(json.dumps(ev, separators=(",", ":")) + "\n")
        elif not events_file.exists():
            events_file.write_text("", encoding="utf-8")

        # 3. Permanent deduplicated arXiv paper archive
        papers_file = HISTORY_DIR / "papers.jsonl"
        seen_papers: set[str] = set()
        if papers_file.exists():
            for line in papers_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    seen_papers.add(json.loads(line).get("external_id", ""))

        added_papers = 0
        with papers_file.open("a", encoding="utf-8") as fh:
            for p in papers:
                ext_id = p.get("external_id")
                if ext_id and ext_id not in seen_papers:
                    rec = {
                        "schema_version": SCHEMA_VERSION,
                        "archived_date": today,
                        **p,
                    }
                    fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
                    seen_papers.add(ext_id)
                    added_papers += 1

        return {
            "snapshots_in_month": len(ordered_snaps),
            "new_change_events": len(new_events),
            "events_logged": new_events,
            "new_papers_archived": added_papers,
        }

    @staticmethod
    def _save_sqlite(models: list[dict[str, Any]]) -> None:
        conn = sqlite3.connect(SQLITE_DB)
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_snapshots (
                snapshot_date TEXT,
                slug TEXT,
                stars INTEGER,
                forks INTEGER,
                hf_downloads INTEGER,
                momentum_score REAL,
                qa_verdict TEXT,
                PRIMARY KEY (snapshot_date, slug)
            )
            """
        )
        today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        for m in models:
            gh = m["live_metrics"]["github"]
            hf = m["live_metrics"]["huggingface"]
            if gh["stars"] > 0 or hf["downloads_30d"] > 0:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO daily_snapshots
                    (snapshot_date, slug, stars, forks, hf_downloads, momentum_score, qa_verdict)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (today, m["slug"], gh["stars"], gh["forks"], hf["downloads_30d"], m["live_metrics"]["momentum_score"], m["qa_verdict"]),
                )
        conn.commit()
        conn.close()


def main() -> int:
    run_id = dt.datetime.now(dt.timezone.utc).strftime("media-%Y%m%d-%H%M%S")
    print(f"[Open Voice & Video AI Radar] Starting 5-agent autonomous pipeline {run_id}")

    print("-> Agent 0 (Hugging Face Discovery Scout)...")
    discoverer = HuggingFaceDiscoveryAgent(min_likes=250, min_downloads=3000, max_new_total=34)
    discovered_models, discovery_summary = discoverer.discover()
    print(
        f"   Scanned {discovery_summary['scanned_unique_repos']} HF repos -> "
        f"{discovery_summary['total_discovered_catalog']} verified discoveries "
        f"(blocked {discovery_summary['rejected_spam_or_repackage']} spam/GGUF/restricted, "
        f"{discovery_summary['rejected_duplicates']} duplicates)."
    )

    seeds = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    for s in seeds:
        s.setdefault("auto_discovered", False)
        s.setdefault("vram_verified", True)
        s.setdefault("vram_source", "Curated spec")

    # Merge curated seed catalog + autonomous HF discoveries (seed takes precedence on slug collision)
    merged_by_slug = {s["slug"]: s for s in seeds}
    for d in discovered_models:
        if d["slug"] not in merged_by_slug:
            merged_by_slug[d["slug"]] = d
    catalog = list(merged_by_slug.values())

    print("-> Agent 1 (Media Paper Scout)...")
    papers = MediaPaperScoutAgent().run(max_results=12)
    print(f"   Found {len(papers)} recent arXiv audio/video papers.")

    print(f"-> Agent 2 (Repo & Hardware Analyst) across {len(catalog)} total models ({len(seeds)} seed + {len(catalog)-len(seeds)} auto-discovered)...")
    analyst = RepoHardwareLicenseAgent()
    enriched = []
    gh_attempted = 0
    gh_200 = 0
    hf_attempted = 0
    hf_200 = 0
    for idx, item in enumerate(catalog, 1):
        rec = analyst.enrich_model(item)
        gh = rec["live_metrics"]["github"]
        hf = rec["live_metrics"]["huggingface"]
        if item.get("github_repo"):
            gh_attempted += 1
            if gh["http_status"] == 200:
                gh_200 += 1
        if item.get("huggingface_id"):
            hf_attempted += 1
            if hf["http_status"] == 200:
                hf_200 += 1
        tag = "AUTO" if item.get("auto_discovered") else "SEED"
        print(
            f"   [{idx:02d}/{len(catalog)}] [{tag}] {item['name']:<30} "
            f"stars={gh['stars']:>6,} hf_dl={hf['downloads_30d']:>10,} mom={rec['live_metrics']['momentum_score']}"
        )
        enriched.append(rec)
        time.sleep(0.08)

    source_health = {
        "github_ok": (gh_attempted == 0) or (gh_200 > 0) or (not analyst.gh_rate_limited),
        "github_200_count": gh_200,
        "github_attempted": gh_attempted,
        "github_rate_limited": analyst.gh_rate_limited,
        "huggingface_ok": (discovery_summary["scanned_unique_repos"] > 0) and (hf_attempted == 0 or hf_200 > 0),
        "huggingface_200_count": hf_200,
        "huggingface_attempted": hf_attempted,
        "arxiv_ok": len(papers) > 0,
        "arxiv_papers_count": len(papers),
    }

    print("-> Agent 3 (Central Authority QA Gatekeeper & Family Deduplicator)...")
    qa = CentralAuthorityQAAgent()
    approved, logs = qa.audit(run_id, enriched)
    canonical, merged_count = qa.group_model_families(approved)
    print(f"   QA gate approved {len(approved)}/{len(enriched)} entries -> {len(canonical)} canonical model families ({merged_count} variants merged).")

    print("-> Agent 4 (Dashboard Synthesizer & Archiver)...")
    payload = DashboardSynthesizerAgent().publish(
        run_id=run_id,
        all_approved=approved,
        canonical_models=canonical,
        merged_variants_count=merged_count,
        papers=papers,
        audit_logs=logs,
        discovery_summary=discovery_summary,
        source_health=source_health,
    )
    print(
        f"[DONE] Published {OUTPUT_JSON} ({payload['stats']['total_models']} canonical families, "
        f"{payload['stats']['merged_variants_count']} merged variants, "
        f"{payload['stats']['commercial_safe_count']} Commercial-Safe, "
        f"{payload['stats']['needs_review_count']} Needs Review)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
