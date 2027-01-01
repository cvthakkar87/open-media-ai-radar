#!/usr/bin/env python3
"""Unit tests for Cloud API pricing normalization, rollups, and Tier 2 hash diffing."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))

from api_pricing_sync import (
    compute_model_rollup,
    evaluate_tier2_hash,
    extract_plain_text_hash,
    normalize_video_price,
    normalize_voice_price,
)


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

    def test_evaluate_tier2_hash_skip_and_change(self) -> None:
        # First-ever fetch: no previous hash -> not flagged as changed
        first = evaluate_tier2_hash(None, "abc123", "2027-01-01T00:00:00+00:00")
        self.assertFalse(first["changed"])
        self.assertFalse(first["needs_review"])
        self.assertEqual(first["source_hash"], "abc123")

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


if __name__ == "__main__":
    unittest.main()
