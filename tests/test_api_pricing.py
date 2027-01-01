#!/usr/bin/env python3
"""Unit tests for Cloud API pricing normalization, rollups, and Tier 2 hash diffing."""

import csv
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "scripts"))

from api_pricing_sync import (
    TIER2_HASH_MODE,
    apply_lkg_route_guard,
    build_tier2_skipped_entry,
    compute_model_rollup,
    evaluate_tier2_hash,
    extract_plain_text_hash,
    extract_pricing_numbers_hash,
    normalize_video_price,
    normalize_voice_price,
)
from api_radar_pages import _dataset_ld, build_changes_rss
from generate_seo_site import write_csv_downloads


class TestApiPricingSync(unittest.TestCase):
    def test_video_normalization(self) -> None:
        self.assertEqual(normalize_video_price(0.05, "per_second"), 3.0)
        self.assertEqual(normalize_video_price(0.12, "per_credit_sec"), 7.2)
        self.assertEqual(normalize_video_price(4.5, "per_minute"), 4.5)
        self.assertEqual(normalize_video_price(0.5, "per_video_5s"), 6.0)
        with self.assertRaises(ValueError):
            normalize_video_price(-0.1, "per_second")
        with self.assertRaises(ValueError):
            normalize_video_price(0.1, "unknown_unit")

    def test_voice_normalization(self) -> None:
        # $0.00004/char * 9000 chars = $0.36 per 10 min speech
        self.assertEqual(normalize_voice_price(0.00004, "per_char"), 0.36)
        # $0.015/1k chars * 9 = $0.135 per 10 min speech
        self.assertEqual(normalize_voice_price(0.015, "per_1k_chars"), 0.135)
        # $0.0001/sec * 600s = $0.06 per 10 min audio
        self.assertEqual(normalize_voice_price(0.0001, "per_second"), 0.06)
        # $0.0043/min * 10 = $0.043 per 10 min audio
        self.assertEqual(normalize_voice_price(0.0043, "per_minute"), 0.043)
        with self.assertRaises(ValueError):
            normalize_voice_price(-1.0, "per_1k_chars")

    def test_compute_model_rollup(self) -> None:
        self.assertEqual(
            compute_model_rollup([]),
            {
                "best_price_usd_normalized": 0.0,
                "best_route_provider": "none",
                "price_spread_pct": 0.0,
                "price_spread_label": "Single-host tiers",
            },
        )
        single = [{"provider_id": "fal", "normalized_price_usd": 4.2, "tier_group": "g1", "tier_group_label": "Tier 1"}]
        self.assertEqual(
            compute_model_rollup(single),
            {
                "best_price_usd_normalized": 4.2,
                "best_route_provider": "fal",
                "price_spread_pct": 0.0,
                "price_spread_label": "Single-host tiers",
            },
        )
        # Same comparable tier_group across distinct providers -> real cross-host spread
        multi = [
            {"provider_id": "runway", "normalized_price_usd": 14.76, "tier_group": "kling-4.5-1080p", "tier_group_label": "Kling 4.5 Preview 1080p"},
            {"provider_id": "replicate", "normalized_price_usd": 11.82, "tier_group": "kling-4.5-1080p", "tier_group_label": "Kling 4.5 Preview 1080p"},
            {"provider_id": "fal", "normalized_price_usd": 14.1, "tier_group": "kling-4.5-1080p", "tier_group_label": "Kling 4.5 Preview 1080p"},
        ]
        res = compute_model_rollup(multi)
        self.assertEqual(res["best_price_usd_normalized"], 11.82)
        self.assertEqual(res["best_route_provider"], "replicate")
        self.assertEqual(res["price_spread_pct"], round(((14.76 - 11.82) / 11.82) * 100.0, 1))
        self.assertEqual(res["price_spread_label"], "Kling 4.5 Preview 1080p")

    def test_compute_model_rollup_ignores_mixed_tiers(self) -> None:
        # Mixing 720p Lite ($1.50) and 1080p Pro ($40.92) in separate single-host tier groups must NOT inflate spread
        mixed = [
            {"provider_id": "replicate", "normalized_price_usd": 1.50, "tier_group": "720p_lite", "tier_group_label": "720p Lite"},
            {"provider_id": "fal", "normalized_price_usd": 40.92, "tier_group": "1080p_pro", "tier_group_label": "1080p Pro"},
        ]
        res = compute_model_rollup(mixed)
        self.assertEqual(res["best_price_usd_normalized"], 1.50)
        self.assertEqual(res["best_route_provider"], "replicate")
        self.assertEqual(res["price_spread_pct"], 0.0)
        self.assertEqual(res["price_spread_label"], "Single-host tiers")

        # Adding a comparable second host inside 1080p_pro computes ONLY that group's spread
        mixed_with_pair = mixed + [
            {"provider_id": "runway", "normalized_price_usd": 24.00, "tier_group": "1080p_pro", "tier_group_label": "1080p Pro"},
        ]
        res2 = compute_model_rollup(mixed_with_pair)
        self.assertEqual(res2["best_price_usd_normalized"], 1.50)
        self.assertEqual(res2["best_route_provider"], "replicate")
        self.assertEqual(res2["price_spread_pct"], round(((40.92 - 24.00) / 24.00) * 100.0, 1))
        self.assertEqual(res2["price_spread_label"], "1080p Pro")

    def test_extract_plain_text_hash_ignores_boilerplate(self) -> None:
        html_a = "<html><head><script>var t=1;</script><style>.a{color:red}</style></head><body><nav>Menu A</nav><main><p>Price:   $0.05/sec</p></main><footer>2026</footer></body></html>"
        html_b = "<html><head><script>var t=999;</script></head><body><nav>Menu B</nav><main><p>Price: $0.05/sec</p></main><footer>2027</footer></body></html>"
        html_c = "<html><body><main><p>Price: $0.08/sec</p></main></body></html>"
        self.assertEqual(extract_plain_text_hash(html_a), extract_plain_text_hash(html_b))
        self.assertNotEqual(extract_plain_text_hash(html_a), extract_plain_text_hash(html_c))

    def test_extract_pricing_numbers_hash_ignores_marketing_copy(self) -> None:
        page_a = "<main><h1>Best Voice AI!</h1><p>Starter: $5/mo for 30,000 credits</p><p>API: $0.15/sec</p></main>"
        page_b = "<main><h1>New 2027 Headline &amp; Trusted by Teams</h1><p>API: $0.15 / sec</p><p>Plan: $5/mo with 30000 credits included</p></main>"
        page_c = "<main><h1>Best Voice AI!</h1><p>Starter: $11/mo for 30,000 credits</p><p>API: $0.15/sec</p></main>"
        h_a, n_a = extract_pricing_numbers_hash(page_a)
        h_b, n_b = extract_pricing_numbers_hash(page_b)
        h_c, _ = extract_pricing_numbers_hash(page_c)
        self.assertEqual(n_a, 3)
        self.assertEqual(n_a, n_b)
        self.assertEqual(h_a, h_b)
        self.assertNotEqual(h_a, h_c)

    def test_evaluate_tier2_hash_skip_and_change(self) -> None:
        # First-ever fetch: no previous hash -> not flagged as changed
        first = evaluate_tier2_hash(None, "abc123", "2027-01-01T00:00:00+00:00")
        self.assertFalse(first["changed"])
        self.assertFalse(first["needs_review"])
        self.assertEqual(first["source_hash"], "abc123")
        self.assertEqual(first["hash_mode"], TIER2_HASH_MODE)

        # Same hash on next run -> skipped (changed=False, needs_review=False, timestamp updated)
        same = evaluate_tier2_hash(first, "abc123", "2027-01-02T00:00:00+00:00")
        self.assertFalse(same["changed"])
        self.assertFalse(same["needs_review"])
        self.assertEqual(same["last_verified_at"], "2027-01-02T00:00:00+00:00")

        # Different hash -> flagged changed=True, needs_review=True
        diff = evaluate_tier2_hash(same, "def456", "2027-01-03T00:00:00+00:00")
        self.assertTrue(diff["changed"])
        self.assertTrue(diff["needs_review"])
        self.assertEqual(diff["prev_hash"], "abc123")
        self.assertEqual(diff["source_hash"], "def456")
        self.assertEqual(diff["last_changed_at"], "2027-01-03T00:00:00+00:00")

        # Legacy entry without hash_mode -> baseline reset cleanly (no false diff)
        legacy = {"source_hash": "old_fulltext_hash", "last_verified_at": "2027-01-01T00:00:00+00:00"}
        migrated = evaluate_tier2_hash(legacy, "new_numeric_hash", "2027-01-02T00:00:00+00:00")
        self.assertFalse(migrated["changed"])
        self.assertFalse(migrated["needs_review"])
        self.assertEqual(migrated["hash_mode"], TIER2_HASH_MODE)

    def test_build_tier2_skipped_entry_preserves_hash(self) -> None:
        cfg = {"provider_id": "deepgram", "name": "Deepgram Pricing", "url": "https://deepgram.com/pricing"}
        prev = {"source_hash": "keepme", "hash_mode": TIER2_HASH_MODE, "pricing_token_count": 12, "last_verified_at": "2027-01-01T00:00:00+00:00"}
        skipped = build_tier2_skipped_entry(cfg, prev, 429, "HTTP 429")
        self.assertEqual(skipped["source_hash"], "keepme")
        self.assertEqual(skipped["hash_mode"], TIER2_HASH_MODE)
        self.assertEqual(skipped["pricing_token_count"], 12)
        self.assertFalse(skipped["changed"])
        self.assertFalse(skipped["needs_review"])

    def test_apply_lkg_route_guard(self) -> None:
        prev = {"route_id": "kling__fal__v4", "normalized_price_usd": 10.0}
        # Normal change (20%) accepted
        ok, warn = apply_lkg_route_guard({"route_id": "kling__fal__v4", "normalized_price_usd": 12.0}, prev)
        self.assertIsNone(warn)
        self.assertEqual(ok["normalized_price_usd"], 12.0)

        # Boundary 300% change accepted (10 -> 40)
        ok_b, warn_b = apply_lkg_route_guard({"route_id": "kling__fal__v4", "normalized_price_usd": 40.0}, prev)
        self.assertIsNone(warn_b)
        self.assertEqual(ok_b["normalized_price_usd"], 40.0)

        # >300% swing keeps LKG
        guarded, warn_hi = apply_lkg_route_guard({"route_id": "kling__fal__v4", "normalized_price_usd": 45.0}, prev)
        self.assertIsNotNone(warn_hi)
        self.assertEqual(guarded["normalized_price_usd"], 10.0)

        # Drop to 0 keeps LKG
        guarded0, warn0 = apply_lkg_route_guard({"route_id": "kling__fal__v4", "normalized_price_usd": 0.0}, prev)
        self.assertIsNotNone(warn0)
        self.assertEqual(guarded0["normalized_price_usd"], 10.0)

        # Missing upstream candidate keeps LKG
        guarded_m, warn_m = apply_lkg_route_guard(None, prev)
        self.assertIsNotNone(warn_m)
        self.assertEqual(guarded_m["normalized_price_usd"], 10.0)

    def test_build_changes_rss(self) -> None:
        snaps = [
            {
                "route_id": "kling__fal__v4",
                "model_slug": "kling",
                "provider_id": "fal",
                "old_normalized_usd": 10.0,
                "new_normalized_usd": 9.0,
                "pct_change": -10.0,  # Filtered out (<15%)
                "detected_at": "2027-01-01T06:00:00+00:00",
            },
            {
                "route_id": "veo__fal__fast",
                "model_slug": "veo",
                "provider_id": "fal",
                "old_normalized_usd": 10.0,
                "new_normalized_usd": 7.5,
                "pct_change": -25.0,  # Included (>=15%)
                "detected_at": "2027-01-02T06:00:00+00:00",
                "note": "Price drop",
            },
        ]
        dep_events = [
            {
                "event_id": "dep__openai__sora-1__2027-01-03",
                "id": "openai__sora-1",
                "provider_id": "openai",
                "model_name": "sora-1",
                "modality": "video",
                "sunset_date": "2027-06-01",
                "replacement_model_slug": "veo",
                "source_url": "https://platform.openai.com/docs/deprecations",
                "detected_at": "2027-01-03T06:00:00+00:00",
            }
        ]
        xml_text = build_changes_rss("https://voicevideoradar.com", snaps, dep_events, "2027-01-03T06:00:00+00:00")
        root = ET.fromstring(xml_text)
        self.assertEqual(root.tag, "rss")
        items = root.findall("channel/item")
        self.assertEqual(len(items), 2)
        titles = [it.findtext("title") or "" for it in items]
        self.assertIn("sora-1", titles[0])
        self.assertIn("25.0%", titles[1])

        empty_xml = build_changes_rss("https://voicevideoradar.com", [], [], "2027-01-03T06:00:00+00:00")
        empty_root = ET.fromstring(empty_xml)
        self.assertEqual(len(empty_root.findall("channel/item")), 0)

    def test_dataset_ld_datadownload(self) -> None:
        single = _dataset_ld(
            "https://voicevideoradar.com",
            "/api-pricing/video/",
            "Video Dataset",
            "Desc",
            "2027-01-01",
            csv_paths=["/downloads/video-api-pricing.csv"],
        )
        self.assertTrue(single["isAccessibleForFree"])
        self.assertEqual(single["url"], "https://voicevideoradar.com/api-pricing/video/")
        self.assertEqual(
            single["distribution"],
            {
                "@type": "DataDownload",
                "contentUrl": "https://voicevideoradar.com/downloads/video-api-pricing.csv",
                "encodingFormat": "text/csv",
            },
        )

        dual = _dataset_ld(
            "https://voicevideoradar.com",
            "/calculators/local-vs-api/",
            "Calc Dataset",
            "Desc",
            "2027-01-01",
            csv_paths=["/downloads/video-api-pricing.csv", "/downloads/voice-api-pricing.csv"],
        )
        self.assertIsInstance(dual["distribution"], list)
        self.assertEqual(len(dual["distribution"]), 2)
        self.assertEqual(dual["distribution"][1]["contentUrl"], "https://voicevideoradar.com/downloads/voice-api-pricing.csv")

    def test_write_csv_downloads(self) -> None:
        local_data = {
            "models": [
                {
                    "name": "Kokoro-82M",
                    "slug": "kokoro-82m",
                    "category": "Text-to-Speech",
                    "min_vram_gb": 0,
                    "recommended_vram_gb": None,
                    "mac_ram_gb": 8,
                    "code_license": "Apache-2.0",
                    "weights_license": "Apache-2.0",
                    "commercial_status": "commercial_safe",
                    "geo_restrictions": "None",
                    "license_source_url": "https://huggingface.co/hexgrad/Kokoro-82M",
                    "license_checked_at": "2026-12-31",
                }
            ]
        }
        api_data = {
            "models": [
                {"slug": "kling", "name": "Kling", "modality": "video"},
                {"slug": "elevenlabs", "name": "ElevenLabs", "modality": "voice_tts"},
                {"slug": "speech-to-text-apis", "name": "STT APIs", "modality": "voice_stt"},
            ],
            "routes": [
                {
                    "model_slug": "kling",
                    "provider_id": "fal",
                    "endpoint_id": "kling/v4",
                    "resolution": "1080p",
                    "includes_audio": False,
                    "raw_unit": "per_second",
                    "raw_price_usd": 0.2,
                    "normalized_unit": "usd_per_min_video",
                    "normalized_price_usd": 12.0,
                    "min_monthly_commitment_usd": 0,
                    "credits_expire": False,
                    "source_url": "https://fal.ai",
                    "last_verified_at": "2027-01-01T00:00:00+00:00",
                },
                {
                    "model_slug": "elevenlabs",
                    "provider_id": "elevenlabs",
                    "endpoint_id": "elevenlabs/v3",
                    "raw_unit": "per_char",
                    "raw_price_usd": 0.00008,
                    "normalized_unit": "usd_per_10min_voice",
                    "normalized_price_usd": 0.72,
                    "min_monthly_commitment_usd": 5,
                    "credits_expire": True,
                    "source_url": "https://elevenlabs.io/pricing/api",
                    "last_verified_at": "2027-01-01T00:00:00+00:00",
                },
                {
                    "model_slug": "speech-to-text-apis",
                    "provider_id": "groq",
                    "endpoint_id": "groq/whisper-large-v3-turbo",
                    "raw_unit": "per_second",
                    "raw_price_usd": 0.000011,
                    "normalized_unit": "usd_per_10min_voice",
                    "normalized_price_usd": 0.0066,
                    "min_monthly_commitment_usd": 0,
                    "credits_expire": False,
                    "source_url": "https://groq.com/pricing/",
                    "last_verified_at": "2027-01-01T00:00:00+00:00",
                },
            ],
            "deprecations": [
                {
                    "provider_id": "openai",
                    "model_name": "sora-1",
                    "endpoint_id": "sora-1",
                    "announced_date": "Tracked via LiteLLM",
                    "sunset_date": "2027-06-01",
                    "status": "upcoming",
                    "replacement_model_slug": "veo",
                    "still_hosted_on": ["azure"],
                    "source_url": "https://openai.com",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            counts = write_csv_downloads(local_data, api_data, Path(tmp))
            self.assertEqual(
                counts,
                {
                    "video-api-pricing.csv": 1,
                    "voice-api-pricing.csv": 2,
                    "api-deprecations.csv": 1,
                    "commercial-safe-local-models.csv": 1,
                },
            )
            with (Path(tmp) / "commercial-safe-local-models.csv").open("r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(rows[0]["recommended_vram_gb"], "Not verified yet")
            with (Path(tmp) / "voice-api-pricing.csv").open("r", encoding="utf-8") as fh:
                vrows = list(csv.DictReader(fh))
            self.assertEqual({r["modality"] for r in vrows}, {"voice_tts", "voice_stt"})


if __name__ == "__main__":
    unittest.main()
