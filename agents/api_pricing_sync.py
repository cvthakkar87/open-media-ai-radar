#!/usr/bin/env python3
"""
Cloud API Pricing & Deprecation Sync Worker (Pure Python 3.12 stdlib)

Ingests real live cloud API pricing and deprecation notices for AI video, voice,
and audio models across 10 normalized providers, writing structured JSON/JSONL
files under data/api_radar/:

  - data/api_radar/api_models.json            (ApiModel catalog + rollups)
  - data/api_radar/api_routes.json            (ApiRoute normalized rates)
  - data/api_radar/api_price_snapshots.jsonl  (append-only price change log)
  - data/api_radar/api_deprecations.json      (ApiDeprecation tracker)
  - data/api_radar/tier2_page_hashes.json     (SHA-256 diff cache + RunPod baselines)

Tiers:
  - Tier 1A: fal.ai Pricing API (if FAL_KEY env var is set; skips gracefully otherwise)
  - Tier 1B: LiteLLM public model_prices_and_context_window.json + changelog.xml
  - Tier 2:  SHA-256 plain-text hash diffing on official pricing pages
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RADAR_DATA_JSON = DATA_DIR / "radar_data.json"
API_RADAR_DIR = DATA_DIR / "api_radar"

API_MODELS_PATH = API_RADAR_DIR / "api_models.json"
API_ROUTES_PATH = API_RADAR_DIR / "api_routes.json"
API_SNAPSHOTS_PATH = API_RADAR_DIR / "api_price_snapshots.jsonl"
API_DEPRECATIONS_PATH = API_RADAR_DIR / "api_deprecations.json"
API_DEPRECATION_EVENTS_PATH = API_RADAR_DIR / "api_deprecation_events.jsonl"
TIER2_HASHES_PATH = API_RADAR_DIR / "tier2_page_hashes.json"
TIER2_HASH_MODE = "numeric_pricing_v1"

LITELLM_COSTS_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
LITELLM_CHANGELOG_URL = "https://models.litellm.ai/changelog.xml"
FAL_PRICING_API_URL = "https://api.fal.ai/v1/models/pricing"

USER_AGENT = "VoiceVideoRadar/1.0 (+https://voicevideoradar.com)"

# Reference cloud GPU hourly baselines (used for Local vs. Rent GPU vs. Cloud API math)
RUNPOD_GPU_BASELINES = [
    {
        "gpu_id": "l4_24gb",
        "name": "NVIDIA L4 (24 GB VRAM)",
        "provider": "RunPod",
        "hourly_usd": 0.44,
        "vram_gb": 24,
        "notes": "Reference Baseline (verify current rate at runpod.io/pricing)",
        "source_url": "https://www.runpod.io/pricing",
    },
    {
        "gpu_id": "rtx_4090_24gb",
        "name": "NVIDIA RTX 4090 (24 GB VRAM)",
        "provider": "RunPod",
        "hourly_usd": 0.59,
        "vram_gb": 24,
        "notes": "Reference Baseline (verify current rate at runpod.io/pricing)",
        "source_url": "https://www.runpod.io/pricing",
    },
    {
        "gpu_id": "a100_80gb",
        "name": "NVIDIA A100 (80 GB VRAM)",
        "provider": "RunPod",
        "hourly_usd": 1.64,
        "vram_gb": 80,
        "notes": "Reference Baseline (verify current rate at runpod.io/pricing)",
        "source_url": "https://www.runpod.io/pricing",
    },
    {
        "gpu_id": "vast_rtx_4090_spot",
        "name": "RTX 4090 Spot (24 GB VRAM)",
        "provider": "Vast.ai",
        "hourly_usd": 0.35,
        "vram_gb": 24,
        "notes": "Spot Reference Baseline (verify current rate at cloud.vast.ai)",
        "source_url": "https://cloud.vast.ai/?ref_id=934170",
    },
]

# Tier 2 official pricing pages to hash-diff daily (zero LLM calls when unchanged)
TIER2_PRICING_PAGES = [
    {
        "provider_id": "elevenlabs",
        "name": "ElevenLabs API Pricing",
        "url": "https://elevenlabs.io/pricing/api",
    },
    {
        "provider_id": "deepgram",
        "name": "Deepgram Pricing",
        "url": "https://deepgram.com/pricing",
    },
    {
        "provider_id": "cartesia",
        "name": "Cartesia Pricing",
        "url": "https://cartesia.ai/pricing",
    },
    {
        "provider_id": "runway",
        "name": "Runway API Pricing Docs",
        "url": "https://docs.dev.runwayml.com/guides/pricing/",
    },
    {
        "provider_id": "minimax",
        "name": "MiniMax API Pricing",
        "url": "https://www.minimax.io/price",
    },
    {
        "provider_id": "runpod",
        "name": "RunPod GPU Pricing",
        "url": "https://www.runpod.io/pricing",
    },
]

PROVIDER_META: dict[str, dict[str, str]] = {
    "fal": {"label": "fal.ai", "default_url": "https://fal.ai/pricing"},
    "replicate": {"label": "Replicate", "default_url": "https://replicate.com/pricing"},
    "google_vertex": {"label": "Google Vertex AI", "default_url": "https://cloud.google.com/vertex-ai/generative-ai/pricing"},
    "openai": {"label": "OpenAI Direct", "default_url": "https://openai.com/api/pricing/"},
    "elevenlabs": {"label": "ElevenLabs Direct", "default_url": "https://elevenlabs.io/pricing/api"},
    "deepgram": {"label": "Deepgram Direct", "default_url": "https://deepgram.com/pricing"},
    "cartesia": {"label": "Cartesia Direct", "default_url": "https://cartesia.ai/pricing"},
    "runway": {"label": "Runway API", "default_url": "https://docs.dev.runwayml.com/guides/pricing/"},
    "minimax": {"label": "MiniMax Direct", "default_url": "https://www.minimax.io/price"},
    "together": {"label": "Together AI", "default_url": "https://www.together.ai/pricing"},
    "dashscope": {"label": "Alibaba DashScope", "default_url": "https://www.alibabacloud.com/help/en/model-studio/billing"},
    "volcengine": {"label": "ByteDance Volcengine", "default_url": "https://www.volcengine.com/docs/82379/1099320"},
    "groq": {"label": "Groq", "default_url": "https://groq.com/pricing/"},
    "cloudflare": {"label": "Cloudflare Workers AI", "default_url": "https://developers.cloudflare.com/workers-ai/platform/pricing/"},
    "azure": {"label": "Azure OpenAI", "default_url": "https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/"},
}

# Tracked API model catalog + exact verified LiteLLM keys
TRACKED_MODELS: list[dict[str, Any]] = [
    {
        "slug": "kling",
        "name": "Kling 4.5 / 4 / 2.5 Turbo",
        "modality": "video",
        "family": "Kling",
        "local_alternative_slug": "wan-2-2",
        "routes": [
            {"key": "replicate/kwaivgi/kling-v4.5-preview", "provider_id": "replicate", "tier_key": "v4_5_preview", "tier_group": "kling-4.5-1080p", "tier_group_label": "Kling 4.5 Preview 1080p", "res": "1080p", "audio": False, "url": "https://replicate.com/kwaivgi/kling-v4.5-preview"},
            {"key": "fal_ai/kling/v4.5-preview/text-to-video", "provider_id": "fal", "tier_key": "v4_5_preview_t2v", "tier_group": "kling-4.5-1080p", "tier_group_label": "Kling 4.5 Preview 1080p", "res": "1080p", "audio": False, "url": "https://fal.ai/models/kling/v4.5-preview/text-to-video"},
            {"key": "runwayml/kling_4_5", "provider_id": "runway", "tier_key": "kling_4_5", "tier_group": "kling-4.5-1080p", "tier_group_label": "Kling 4.5 Preview 1080p", "res": "1080p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/", "min_monthly": 0, "credits_expire": False},
            {"key": "runwayml/kling_4", "provider_id": "runway", "tier_key": "kling_4", "tier_group": "kling-4-720p", "tier_group_label": "Kling 4 720p", "res": "720p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/"},
            {"key": "runwayml/kling_4", "provider_id": "runway", "tier_key": "kling_4_1080p", "tier_group": "kling-4-1080p", "tier_group_label": "Kling 4 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://docs.dev.runwayml.com/guides/pricing/"},
            {"key": "fal_ai/kling/v4/text-to-video", "provider_id": "fal", "tier_key": "v4_t2v", "tier_group": "kling-4-1080p", "tier_group_label": "Kling 4 1080p", "res": "1080p", "audio": False, "url": "https://fal.ai/models/kling/v4/text-to-video"},
            {"key": "fal_ai/kling/v4/flash/text-to-video", "provider_id": "fal", "tier_key": "v4_flash_t2v", "tier_group": "kling-4-flash-720p", "tier_group_label": "Kling 4 Flash 720p", "res": "720p", "audio": False, "url": "https://fal.ai/models/kling/v4/flash/text-to-video"},
            {"key": "fal_ai/fal-ai/kling-video/v2.5-turbo/pro/text-to-video", "provider_id": "fal", "tier_key": "v2_5_turbo_pro", "tier_group": "kling-2.5-turbo-pro-1080p", "tier_group_label": "Kling 2.5 Turbo Pro 1080p", "res": "1080p", "audio": False, "url": "https://fal.ai/models/fal-ai/kling-video/v2.5-turbo/pro/text-to-video"},
            {"key": "replicate/kwaivgi/kling-v2.5-turbo-pro", "provider_id": "replicate", "tier_key": "v2_5_turbo_pro", "tier_group": "kling-2.5-turbo-pro-1080p", "tier_group_label": "Kling 2.5 Turbo Pro 1080p", "res": "1080p", "audio": False, "url": "https://replicate.com/kwaivgi/kling-v2.5-turbo-pro"},
            {"key": "runwayml/kling2.5_turbo_pro", "provider_id": "runway", "tier_key": "v2_5_turbo_pro", "tier_group": "kling-2.5-turbo-pro-1080p", "tier_group_label": "Kling 2.5 Turbo Pro 1080p", "res": "1080p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/"},
        ],
    },
    {
        "slug": "veo",
        "name": "Google Veo 3.1 / Fast / Lite",
        "modality": "video",
        "family": "Veo",
        "local_alternative_slug": "wan-2-2",
        "routes": [
            {"key": "vertex_ai/veo-3.1-generate-001", "provider_id": "google_vertex", "tier_key": "veo_3_1", "tier_group": "veo-3.1-1080p-audio", "tier_group_label": "Veo 3.1 1080p + Audio", "res": "1080p", "audio": True, "url": "https://cloud.google.com/vertex-ai/generative-ai/pricing"},
            {"key": "fal_ai/fal-ai/veo3.1", "provider_id": "fal", "tier_key": "veo_3_1", "tier_group": "veo-3.1-1080p-audio", "tier_group_label": "Veo 3.1 1080p + Audio", "res": "1080p", "audio": True, "url": "https://fal.ai/models/fal-ai/veo3.1"},
            {"key": "vertex_ai/veo-3.1-fast-generate-001", "provider_id": "google_vertex", "tier_key": "veo_3_1_fast_720p", "tier_group": "veo-3.1-fast-720p-audio", "tier_group_label": "Veo 3.1 Fast 720p + Audio", "res": "720p", "audio": True, "url": "https://cloud.google.com/vertex-ai/generative-ai/pricing"},
            {"key": "vertex_ai/veo-3.1-fast-generate-001", "provider_id": "google_vertex", "tier_key": "veo_3_1_fast_1080p", "tier_group": "veo-3.1-fast-1080p-audio", "tier_group_label": "Veo 3.1 Fast 1080p + Audio", "res": "1080p", "audio": True, "cost_field": "output_cost_per_second_1080p", "url": "https://cloud.google.com/vertex-ai/generative-ai/pricing"},
            {"key": "fal_ai/fal-ai/veo3.1/fast", "provider_id": "fal", "tier_key": "veo_3_1_fast_1080p", "tier_group": "veo-3.1-fast-1080p-audio", "tier_group_label": "Veo 3.1 Fast 1080p + Audio", "res": "1080p", "audio": True, "url": "https://fal.ai/models/fal-ai/veo3.1/fast"},
            {"key": "vertex_ai/veo-3.1-lite-generate-001", "provider_id": "google_vertex", "tier_key": "veo_3_1_lite_720p", "tier_group": "veo-3.1-lite-720p", "tier_group_label": "Veo 3.1 Lite 720p", "res": "720p", "audio": False, "url": "https://cloud.google.com/vertex-ai/generative-ai/pricing"},
            {"key": "vertex_ai/veo-3.1-lite-generate-001", "provider_id": "google_vertex", "tier_key": "veo_3_1_lite_1080p", "tier_group": "veo-3.1-lite-1080p", "tier_group_label": "Veo 3.1 Lite 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://cloud.google.com/vertex-ai/generative-ai/pricing"},
            {"key": "fal_ai/fal-ai/veo3.1/lite", "provider_id": "fal", "tier_key": "veo_3_1_lite_720p", "tier_group": "veo-3.1-lite-720p", "tier_group_label": "Veo 3.1 Lite 720p", "res": "720p", "audio": False, "url": "https://fal.ai/models/fal-ai/veo3.1/lite"},
        ],
    },
    {
        "slug": "seedance",
        "name": "ByteDance Seedance 2.0 / 1.0",
        "modality": "video",
        "family": "Seedance",
        "local_alternative_slug": "wan-2-2",
        "routes": [
            {"key": "volcengine/doubao-seedance-2-0-260128", "provider_id": "volcengine", "tier_key": "v2_0_720p", "tier_group": "seedance-2.0-720p", "tier_group_label": "Seedance 2.0 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://www.volcengine.com/docs/82379/1099320"},
            {"key": "volcengine/doubao-seedance-2-0-260128", "provider_id": "volcengine", "tier_key": "v2_0_1080p", "tier_group": "seedance-2.0-1080p", "tier_group_label": "Seedance 2.0 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://www.volcengine.com/docs/82379/1099320"},
            {"key": "fal_ai/bytedance/seedance-2.0/text-to-video", "provider_id": "fal", "tier_key": "v2_0_720p", "tier_group": "seedance-2.0-720p", "tier_group_label": "Seedance 2.0 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://fal.ai/models/bytedance/seedance-2.0/text-to-video"},
            {"key": "fal_ai/bytedance/seedance-2.0/text-to-video", "provider_id": "fal", "tier_key": "v2_0_1080p", "tier_group": "seedance-2.0-1080p", "tier_group_label": "Seedance 2.0 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://fal.ai/models/bytedance/seedance-2.0/text-to-video"},
            {"key": "fal_ai/bytedance/seedance-2.0/us/text-to-video", "provider_id": "fal", "tier_key": "v2_0_us_720p", "tier_group": "seedance-2.0-720p", "tier_group_label": "Seedance 2.0 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://fal.ai/models/bytedance/seedance-2.0/us/text-to-video"},
            {"key": "runwayml/seedance2", "provider_id": "runway", "tier_key": "v2_0_720p", "tier_group": "seedance-2.0-720p", "tier_group_label": "Seedance 2.0 720p", "res": "720p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/"},
            {"key": "runwayml/seedance2", "provider_id": "runway", "tier_key": "v2_0_1080p", "tier_group": "seedance-2.0-1080p", "tier_group_label": "Seedance 2.0 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://docs.dev.runwayml.com/guides/pricing/"},
            {"key": "replicate/bytedance/seedance-1-pro", "provider_id": "replicate", "tier_key": "v1_pro_720p", "tier_group": "seedance-1-pro-720p", "tier_group_label": "Seedance 1.0 Pro 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://replicate.com/bytedance/seedance-1-pro"},
            {"key": "replicate/bytedance/seedance-1-pro-fast", "provider_id": "replicate", "tier_key": "v1_pro_fast_720p", "tier_group": "seedance-1-pro-fast-720p", "tier_group_label": "Seedance 1.0 Pro Fast 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://replicate.com/bytedance/seedance-1-pro-fast"},
            {"key": "replicate/bytedance/seedance-1-lite", "provider_id": "replicate", "tier_key": "v1_lite_720p", "tier_group": "seedance-1-lite-720p", "tier_group_label": "Seedance 1.0 Lite 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://replicate.com/bytedance/seedance-1-lite"},
        ],
    },
    {
        "slug": "wan-video",
        "name": "Alibaba Wan 3.0 / 2.7 / 2.2",
        "modality": "video",
        "family": "Wan",
        "local_alternative_slug": "wan-2-2",
        "routes": [
            {"key": "fal_ai/fal-ai/wan/v2.2-a14b/text-to-video", "provider_id": "fal", "tier_key": "v2_2_a14b_720p", "tier_group": "wan-2.2-a14b-720p", "tier_group_label": "Wan 2.2 A14B 720p", "res": "720p", "audio": False, "url": "https://fal.ai/models/fal-ai/wan/v2.2-a14b/text-to-video"},
            {"key": "dashscope/wan3.0-video", "provider_id": "dashscope", "tier_key": "v3_0_720p", "tier_group": "wan-3.0-720p", "tier_group_label": "Wan 3.0 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://www.alibabacloud.com/help/en/model-studio/billing"},
            {"key": "fal_ai/alibaba/wan-3.0/text-to-video", "provider_id": "fal", "tier_key": "v3_0_720p", "tier_group": "wan-3.0-720p", "tier_group_label": "Wan 3.0 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://fal.ai/models/alibaba/wan-3.0/text-to-video"},
            {"key": "fal_ai/alibaba/wan-3.0/text-to-video", "provider_id": "fal", "tier_key": "v3_0_1080p", "tier_group": "wan-3.0-1080p", "tier_group_label": "Wan 3.0 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://fal.ai/models/alibaba/wan-3.0/text-to-video"},
            {"key": "replicate/alibaba/wan-3", "provider_id": "replicate", "tier_key": "v3_0_720p", "tier_group": "wan-3.0-720p", "tier_group_label": "Wan 3.0 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://replicate.com/alibaba/wan-3"},
            {"key": "replicate/alibaba/wan-3", "provider_id": "replicate", "tier_key": "v3_0_1080p", "tier_group": "wan-3.0-1080p", "tier_group_label": "Wan 3.0 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://replicate.com/alibaba/wan-3"},
            {"key": "dashscope/wan2.7-t2v", "provider_id": "dashscope", "tier_key": "v2_7_720p", "tier_group": "wan-2.7-720p", "tier_group_label": "Wan 2.7 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://www.alibabacloud.com/help/en/model-studio/billing"},
            {"key": "fal_ai/fal-ai/wan/v2.7/text-to-video", "provider_id": "fal", "tier_key": "v2_7_720p", "tier_group": "wan-2.7-720p", "tier_group_label": "Wan 2.7 720p", "res": "720p", "audio": False, "cost_field": "output_cost_per_second_720p", "url": "https://fal.ai/models/fal-ai/wan/v2.7/text-to-video"},
        ],
    },
    {
        "slug": "runway-gen-4",
        "name": "Runway Gen-4.5 / Gen-4 Turbo",
        "modality": "video",
        "family": "Runway",
        "local_alternative_slug": "wan-2-2",
        "routes": [
            {"key": "runwayml/gen4_turbo", "provider_id": "runway", "tier_key": "gen4_turbo_720p", "tier_group": "runway-gen4-turbo-720p", "tier_group_label": "Gen-4 Turbo 720p", "res": "720p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/", "raw_unit_override": "per_credit_sec"},
            {"key": "runwayml/gen4.5", "provider_id": "runway", "tier_key": "gen4_5_1080p", "tier_group": "runway-gen4.5-1080p", "tier_group_label": "Gen-4.5 1080p", "res": "1080p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/", "raw_unit_override": "per_credit_sec"},
        ],
    },
    {
        "slug": "minimax-hailuo",
        "name": "MiniMax Hailuo 02 / H3 Max",
        "modality": "video",
        "family": "MiniMax",
        "local_alternative_slug": "wan-2-2",
        "routes": [
            {"key": "fal_ai/fal-ai/minimax/hailuo-02/standard/text-to-video", "provider_id": "fal", "tier_key": "hailuo_02_std_720p", "tier_group": "hailuo_02_std_720p", "tier_group_label": "Hailuo 02 Standard 720p", "res": "720p", "audio": False, "url": "https://fal.ai/models/fal-ai/minimax/hailuo-02/standard/text-to-video"},
            {"key": "fal_ai/fal-ai/minimax/hailuo-02/pro/text-to-video", "provider_id": "fal", "tier_key": "hailuo_02_pro_1080p", "tier_group": "hailuo_02_pro_1080p", "tier_group_label": "Hailuo 02 Pro 1080p", "res": "1080p", "audio": False, "url": "https://fal.ai/models/fal-ai/minimax/hailuo-02/pro/text-to-video"},
            {"key": "fal_ai/minimax/h3-max-turbo/text-to-video", "provider_id": "fal", "tier_key": "h3_max_turbo_480p", "tier_group": "h3_max_turbo_480p", "tier_group_label": "Hailuo H3 Max Turbo 480p", "res": "480p", "audio": False, "cost_field": "output_cost_per_second_480p", "url": "https://fal.ai/models/minimax/h3-max-turbo/text-to-video"},
            {"key": "fal_ai/minimax/h3-max-turbo/text-to-video", "provider_id": "fal", "tier_key": "h3_max_turbo_1080p", "tier_group": "h3_max_turbo_1080p", "tier_group_label": "Hailuo H3 Max Turbo 1080p", "res": "1080p", "audio": False, "cost_field": "output_cost_per_second_1080p", "url": "https://fal.ai/models/minimax/h3-max-turbo/text-to-video"},
            {"key": "runwayml/hailuo3", "provider_id": "runway", "tier_key": "hailuo3_720p", "tier_group": "hailuo3_720p", "tier_group_label": "Hailuo 3 720p", "res": "720p", "audio": False, "url": "https://docs.dev.runwayml.com/guides/pricing/", "credits_expire": True},
        ],
    },
    # VOICE TTS
    {
        "slug": "elevenlabs",
        "name": "ElevenLabs v4 / v4 Turbo / v3 / Flash",
        "modality": "voice_tts",
        "family": "ElevenLabs",
        "local_alternative_slug": "kokoro-82m",
        "routes": [
            {"key": "elevenlabs/eleven_v4", "provider_id": "elevenlabs", "tier_key": "eleven_v4_direct", "tier_group": "eleven-v4", "tier_group_label": "ElevenLabs v4", "url": "https://elevenlabs.io/pricing/api", "min_monthly": 5, "credits_expire": True},
            {"key": "elevenlabs/eleven_v4_turbo", "provider_id": "elevenlabs", "tier_key": "eleven_v4_turbo_direct", "tier_group": "eleven-v4-turbo", "tier_group_label": "ElevenLabs v4 Turbo", "url": "https://elevenlabs.io/pricing/api", "min_monthly": 5, "credits_expire": True},
            {"key": "elevenlabs/eleven_v3", "provider_id": "elevenlabs", "tier_key": "eleven_v3_direct", "tier_group": "eleven-v3", "tier_group_label": "ElevenLabs v3", "url": "https://elevenlabs.io/pricing/api", "min_monthly": 5, "credits_expire": True},
            {"key": "elevenlabs/eleven_flash_v2_5", "provider_id": "elevenlabs", "tier_key": "flash_v2_5_direct", "tier_group": "eleven-flash-2.5", "tier_group_label": "ElevenLabs Flash v2.5", "url": "https://elevenlabs.io/pricing/api", "min_monthly": 5, "credits_expire": True},
            {"key": "replicate/elevenlabs/v3", "provider_id": "replicate", "tier_key": "eleven_v3_payg", "tier_group": "eleven-v3", "tier_group_label": "ElevenLabs v3", "url": "https://replicate.com/elevenlabs/v3", "min_monthly": 0, "credits_expire": False},
            {"key": "replicate/elevenlabs/flash-v2.5", "provider_id": "replicate", "tier_key": "flash_v2_5_payg", "tier_group": "eleven-flash-2.5", "tier_group_label": "ElevenLabs Flash v2.5", "url": "https://replicate.com/elevenlabs/flash-v2.5", "min_monthly": 0, "credits_expire": False},
        ],
    },
    {
        "slug": "deepgram-aura",
        "name": "Deepgram Aura / Aura-2 TTS",
        "modality": "voice_tts",
        "family": "Deepgram",
        "local_alternative_slug": "kokoro-82m",
        "routes": [
            {"key": "deepgram/aura", "provider_id": "deepgram", "tier_key": "aura_v1", "tier_group": "aura_v1", "tier_group_label": "Deepgram Aura v1", "url": "https://deepgram.com/pricing", "min_monthly": 0, "credits_expire": False},
            {"key": "deepgram/aura-2", "provider_id": "deepgram", "tier_key": "aura_v2", "tier_group": "aura_v2", "tier_group_label": "Deepgram Aura-2", "url": "https://deepgram.com/pricing", "min_monthly": 0, "credits_expire": False},
        ],
    },
    {
        "slug": "cartesia-sonic",
        "name": "Cartesia Sonic TTS",
        "modality": "voice_tts",
        "family": "Cartesia",
        "local_alternative_slug": "chatterbox",
        "routes": [
            {"key": "together_ai/cartesia/sonic", "provider_id": "together", "tier_key": "sonic_payg", "tier_group": "sonic_payg", "tier_group_label": "Cartesia Sonic", "url": "https://www.together.ai/pricing", "min_monthly": 0, "credits_expire": False},
            {"key": "together_ai/cartesia/sonic-3", "provider_id": "together", "tier_key": "sonic_3_payg", "tier_group": "cartesia-sonic-3", "tier_group_label": "Cartesia Sonic 3", "url": "https://www.together.ai/pricing", "min_monthly": 0, "credits_expire": False},
            {"key": "opencode/sonic-3", "provider_id": "cartesia", "tier_key": "sonic_3_ref", "tier_group": "cartesia-sonic-3", "tier_group_label": "Cartesia Sonic 3", "url": "https://cartesia.ai/pricing", "min_monthly": 5, "credits_expire": True},
        ],
    },
    {
        "slug": "openai-tts",
        "name": "OpenAI TTS-1 / HD / GPT-4o Mini TTS",
        "modality": "voice_tts",
        "family": "OpenAI",
        "local_alternative_slug": "kokoro-82m",
        "routes": [
            {"key": "tts-1", "provider_id": "openai", "tier_key": "tts_1", "tier_group": "tts_1", "tier_group_label": "OpenAI TTS-1", "url": "https://openai.com/api/pricing/", "min_monthly": 0, "credits_expire": False},
            {"key": "tts-1-hd", "provider_id": "openai", "tier_key": "tts_1_hd", "tier_group": "tts_1_hd", "tier_group_label": "OpenAI TTS-1 HD", "url": "https://openai.com/api/pricing/", "min_monthly": 0, "credits_expire": False},
            {"key": "gpt-4o-mini-tts", "provider_id": "openai", "tier_key": "gpt4o_mini_tts", "tier_group": "gpt4o_mini_tts", "tier_group_label": "GPT-4o Mini TTS", "url": "https://openai.com/api/pricing/", "min_monthly": 0, "credits_expire": False},
        ],
    },
    {
        "slug": "minimax-speech",
        "name": "MiniMax Speech 2.6 / 2.8 HD & Turbo",
        "modality": "voice_tts",
        "family": "MiniMax",
        "local_alternative_slug": "voxcpm2",
        "routes": [
            {"key": "minimax/speech-2.6-hd", "provider_id": "minimax", "tier_key": "speech_2_6_hd", "tier_group": "speech_2_6_hd", "tier_group_label": "MiniMax Speech 2.6 HD", "url": "https://www.minimax.io/price", "min_monthly": 0, "credits_expire": True},
            {"key": "minimax/speech-2.6-turbo", "provider_id": "minimax", "tier_key": "speech_2_6_turbo", "tier_group": "speech_2_6_turbo", "tier_group_label": "MiniMax Speech 2.6 Turbo", "url": "https://www.minimax.io/price", "min_monthly": 0, "credits_expire": True},
            {"key": "replicate/minimax/speech-2.8-hd", "provider_id": "replicate", "tier_key": "speech_2_8_hd", "tier_group": "speech_2_8_hd", "tier_group_label": "MiniMax Speech 2.8 HD", "url": "https://replicate.com/minimax/speech-2.8-hd", "min_monthly": 0, "credits_expire": False},
        ],
    },
    {
        "slug": "hosted-open-voice",
        "name": "Hosted Open-Weight Voice (Kokoro, Chatterbox, Qwen3-TTS)",
        "modality": "voice_tts",
        "family": "Open-Weight Hosted",
        "local_alternative_slug": "kokoro-82m",
        "routes": [
            {"key": "together_ai/hexgrad/Kokoro-82M", "provider_id": "together", "tier_key": "kokoro_82m", "tier_group": "kokoro_82m", "tier_group_label": "Kokoro-82M", "url": "https://www.together.ai/pricing", "min_monthly": 0, "credits_expire": False},
            {"key": "replicate/resemble-ai/chatterbox", "provider_id": "replicate", "tier_key": "chatterbox", "tier_group": "chatterbox", "tier_group_label": "Chatterbox", "url": "https://replicate.com/resemble-ai/chatterbox", "min_monthly": 0, "credits_expire": False},
            {"key": "replicate/qwen/qwen3-tts", "provider_id": "replicate", "tier_key": "qwen3_tts", "tier_group": "qwen3_tts", "tier_group_label": "Qwen3-TTS", "url": "https://replicate.com/qwen/qwen3-tts", "min_monthly": 0, "credits_expire": False},
        ],
    },
    # VOICE STT
    {
        "slug": "speech-to-text-apis",
        "name": "STT APIs (Whisper, Deepgram, Groq, Cloudflare, ElevenLabs Scribe)",
        "modality": "voice_stt",
        "family": "STT APIs",
        "local_alternative_slug": "whisper-large-v3-turbo",
        "routes": [
            {"key": "whisper-1", "provider_id": "openai", "tier_key": "whisper_1", "tier_group": "whisper_1", "tier_group_label": "OpenAI Whisper-1", "url": "https://openai.com/api/pricing/", "min_monthly": 0, "credits_expire": False},
            {"key": "deepgram/base-general", "provider_id": "deepgram", "tier_key": "base_general", "tier_group": "base_general", "tier_group_label": "Deepgram Base General", "url": "https://deepgram.com/pricing", "min_monthly": 0, "credits_expire": False},
            {"key": "groq/whisper-large-v3-turbo", "provider_id": "groq", "tier_key": "whisper_v3_turbo", "tier_group": "whisper-large-v3-turbo", "tier_group_label": "Whisper Large v3 Turbo", "url": "https://groq.com/pricing/", "min_monthly": 0, "credits_expire": False},
            {"key": "cloudflare/@cf/openai/whisper-large-v3-turbo", "provider_id": "cloudflare", "tier_key": "whisper_v3_turbo", "tier_group": "whisper-large-v3-turbo", "tier_group_label": "Whisper Large v3 Turbo", "url": "https://developers.cloudflare.com/workers-ai/platform/pricing/", "min_monthly": 0, "credits_expire": False},
            {"key": "elevenlabs/scribe_v3_live", "provider_id": "elevenlabs", "tier_key": "scribe_v3_live", "tier_group": "scribe_v3_live", "tier_group_label": "ElevenLabs Scribe v3 Live", "url": "https://elevenlabs.io/pricing/api", "min_monthly": 5, "credits_expire": True},
        ],
    },
]


# ---------------------------------------------------------------------------
# Pure normalization, rollup & hash-diff helpers (unit tested)
# ---------------------------------------------------------------------------

def normalize_video_price(raw_price_usd: float, raw_unit: str) -> float:
    """Normalizes raw video billing rates to USD per 1 minute (60 seconds) of output."""
    if raw_price_usd < 0:
        raise ValueError("raw_price_usd must be non-negative")
    unit = raw_unit.strip().lower()
    if unit in ("per_second", "per_credit_sec"):
        return round(raw_price_usd * 60.0, 4)
    if unit == "per_minute":
        return round(raw_price_usd, 4)
    if unit == "per_video_5s":
        return round(raw_price_usd * 12.0, 4)
    raise ValueError(f"Unsupported video raw_unit: {raw_unit}")


def normalize_voice_price(raw_price_usd: float, raw_unit: str) -> float:
    """Normalizes raw voice/audio billing rates to USD per 10 minutes (~9,000 chars / 600s)."""
    if raw_price_usd < 0:
        raise ValueError("raw_price_usd must be non-negative")
    unit = raw_unit.strip().lower()
    if unit == "per_char":
        return round(raw_price_usd * 9000.0, 4)
    if unit == "per_1k_chars":
        return round(raw_price_usd * 9.0, 4)
    if unit == "per_second":
        return round(raw_price_usd * 600.0, 4)
    if unit == "per_minute":
        return round(raw_price_usd * 10.0, 4)
    raise ValueError(f"Unsupported voice raw_unit: {raw_unit}")


def compute_model_rollup(routes: list[dict[str, Any]]) -> dict[str, Any]:
    """Computes best normalized rate, cheapest host, and comparable same-tier cross-host spread."""
    valid = [r for r in routes if (r.get("normalized_price_usd") or 0) > 0]
    if not valid:
        return {
            "best_price_usd_normalized": 0.0,
            "best_route_provider": "none",
            "price_spread_pct": 0.0,
            "price_spread_label": "Single-host tiers",
        }
    valid_sorted = sorted(valid, key=lambda r: (r["normalized_price_usd"], r["provider_id"]))
    min_route = valid_sorted[0]
    min_price = min_route["normalized_price_usd"]

    # Group by comparable tier so we never compare e.g. 720p Lite against 1080p Pro
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in valid:
        g_key = str(r.get("tier_group") or "default")
        groups.setdefault(g_key, []).append(r)

    best_spread = 0.0
    best_spread_label = "Single-host tiers"
    best_key = ""
    for g_key, g_routes in groups.items():
        distinct_providers = {r["provider_id"] for r in g_routes}
        if len(distinct_providers) < 2:
            continue
        prices = [float(r["normalized_price_usd"]) for r in g_routes]
        g_min = min(prices)
        g_max = max(prices)
        if g_min <= 0:
            continue
        g_spread = round(((g_max - g_min) / g_min) * 100.0, 1)
        g_label = str(g_routes[0].get("tier_group_label") or g_key)
        if g_spread > best_spread or (g_spread == best_spread and (best_key == "" or g_key < best_key)):
            best_spread = g_spread
            best_spread_label = g_label
            best_key = g_key

    return {
        "best_price_usd_normalized": min_price,
        "best_route_provider": min_route["provider_id"],
        "price_spread_pct": best_spread,
        "price_spread_label": best_spread_label,
    }


def apply_lkg_route_guard(
    candidate: dict[str, Any] | None,
    prev: dict[str, Any] | None,
    max_pct_change: float = 300.0,
) -> tuple[dict[str, Any] | None, str | None]:
    """Protects routes with Last-Known-Good (LKG) fallback on missing data, <=0 prices, or >300% single-run swings."""
    prev_p = float((prev or {}).get("normalized_price_usd") or 0)
    has_lkg = prev is not None and prev_p > 0

    if candidate is None:
        if has_lkg:
            return dict(prev), f"{prev.get('route_id', 'route')}: missing upstream data -> kept LKG ${prev_p}"
        return None, None

    new_p = float(candidate.get("normalized_price_usd") or 0)
    route_id = str(candidate.get("route_id") or (prev or {}).get("route_id") or "route")
    if new_p <= 0:
        if has_lkg:
            return dict(prev), f"{route_id}: normalized price dropped to {new_p} -> kept LKG ${prev_p}"
        return None, f"{route_id}: invalid <=0 price ({new_p}) with no LKG"

    if has_lkg:
        pct_diff = abs((new_p - prev_p) / prev_p) * 100.0
        if pct_diff > max_pct_change:
            return (
                dict(prev),
                f"{route_id}: {pct_diff:.1f}% single-run swing (${prev_p} -> ${new_p}) exceeds {max_pct_change:g}% cap -> kept LKG ${prev_p}",
            )
    return candidate, None


_PRICING_TOKEN_RE = re.compile(
    r"(?:(?:\$|USD\s*)\d+(?:,\d{3})*(?:\.\d+)?(?:\s*/\s*[a-zA-Z0-9]+)?|\b\d+(?:,\d{3})*(?:\.\d+)?\s*(?:credits?|cr)\b(?:\s*/\s*[a-zA-Z0-9]+)?|\b\d+(?:\.\d+)?\s*¢)",
    re.I,
)


def _strip_html_to_text(html_text: str) -> str:
    cleaned = re.sub(
        r"<(script|style|nav|header|footer|noscript|svg)\b[^>]*>.*?</\1>",
        " ",
        html_text,
        flags=re.I | re.S,
    )
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_plain_text_hash(html_text: str) -> str:
    """Strips boilerplate tags (script/style/nav/header/footer) and returns SHA-256 of plain text."""
    return hashlib.sha256(_strip_html_to_text(html_text).encode("utf-8")).hexdigest()


def extract_pricing_numbers(html_text: str) -> list[str]:
    """Extracts normalized currency/price and credit tokens only, ignoring marketing copy."""
    plain = _strip_html_to_text(html_text)
    tokens: list[str] = []
    for raw_tok in _PRICING_TOKEN_RE.findall(plain):
        tok = raw_tok.lower().replace(",", "")
        tok = re.sub(r"\s*/\s*", "/", tok)
        tok = re.sub(r"\s+", " ", tok).strip()
        tokens.append(tok)
    return sorted(tokens)


def extract_pricing_numbers_hash(html_text: str) -> tuple[str, int]:
    """Returns (SHA-256 hash, token_count) computed solely from extracted price/credit numbers."""
    tokens = extract_pricing_numbers(html_text)
    digest = hashlib.sha256("\n".join(tokens).encode("utf-8")).hexdigest()
    return digest, len(tokens)


def evaluate_tier2_hash(
    prev_entry: dict[str, Any] | None,
    new_hash: str,
    now_iso: str,
    hash_mode: str = TIER2_HASH_MODE,
) -> dict[str, Any]:
    """Determines whether a Tier 2 pricing page changed compared to its cached SHA-256 hash."""
    prev_mode = (prev_entry or {}).get("hash_mode")
    # Reset baseline cleanly when migrating hash modes (e.g., full-text -> numeric_pricing_v1)
    prev_hash = (prev_entry or {}).get("source_hash") if prev_mode == hash_mode else None
    if prev_hash and prev_hash == new_hash:
        return {
            "source_hash": new_hash,
            "hash_mode": hash_mode,
            "changed": False,
            "needs_review": False,
            "last_verified_at": now_iso,
            "last_changed_at": (prev_entry or {}).get("last_changed_at"),
        }
    return {
        "source_hash": new_hash,
        "hash_mode": hash_mode,
        "prev_hash": prev_hash,
        "changed": bool(prev_hash),
        "needs_review": bool(prev_hash),
        "last_verified_at": now_iso,
        "last_changed_at": now_iso if prev_hash else (prev_entry or {}).get("last_changed_at"),
    }


def build_tier2_skipped_entry(
    page_cfg: dict[str, Any],
    prev_entry: dict[str, Any] | None,
    http_status: int,
    err: str,
) -> dict[str, Any]:
    """Preserves prior Tier 2 hash state on 403/429/5xx/timeouts without failing the workflow."""
    return {
        "name": page_cfg["name"],
        "url": page_cfg["url"],
        "http_status": http_status,
        "error": err or f"HTTP {http_status}",
        "source_hash": (prev_entry or {}).get("source_hash"),
        "hash_mode": (prev_entry or {}).get("hash_mode"),
        "pricing_token_count": (prev_entry or {}).get("pricing_token_count"),
        "changed": False,
        "needs_review": False,
        "last_verified_at": (prev_entry or {}).get("last_verified_at"),
        "last_changed_at": (prev_entry or {}).get("last_changed_at"),
    }


# ---------------------------------------------------------------------------
# HTTP & extraction helpers
# ---------------------------------------------------------------------------

def _fetch_bytes(url: str, headers: dict[str, str] | None = None, timeout: int = 15) -> tuple[int, bytes, str]:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(), ""
    except urllib.error.HTTPError as exc:
        return int(exc.code), b"", f"HTTP {exc.code}"
    except Exception as exc:
        return 0, b"", str(exc)


def _extract_raw_cost(entry: dict[str, Any], modality: str, cost_field: str | None = None) -> tuple[float | None, str]:
    """Extracts (raw_price_usd, raw_unit) from a LiteLLM pricing entry."""
    if cost_field and entry.get(cost_field) is not None:
        val = float(entry[cost_field])
        if modality == "video":
            return val, "per_second"
        return val, "per_char" if "char" in cost_field else "per_second"

    if modality == "video":
        for field in (
            "output_cost_per_second",
            "output_cost_per_video_per_second",
            "output_cost_per_second_720p",
            "output_cost_per_second_1080p",
        ):
            if entry.get(field) is not None:
                return float(entry[field]), "per_second"
        if entry.get("output_cost_per_video") is not None:
            return float(entry["output_cost_per_video"]), "per_video_5s"
        return None, ""

    # Voice TTS / STT
    if entry.get("input_cost_per_character") is not None:
        return float(entry["input_cost_per_character"]), "per_char"
    if entry.get("input_cost_per_token") is not None and modality == "voice_tts" and entry.get("output_cost_per_second") is None:
        # Some Replicate TTS wrappers encode per-char cost inside input_cost_per_token (e.g. minimax speech)
        return float(entry["input_cost_per_token"]), "per_char"
    if entry.get("output_cost_per_second") is not None and float(entry["output_cost_per_second"]) > 0:
        return float(entry["output_cost_per_second"]), "per_second"
    if entry.get("input_cost_per_second") is not None and float(entry["input_cost_per_second"]) > 0:
        return float(entry["input_cost_per_second"]), "per_second"
    return None, ""


def _map_replacement(key: str, mode: str) -> str:
    kl = key.lower()
    if mode == "video_generation":
        if "sora" in kl or "veo" in kl:
            return "veo"
        if "wan" in kl:
            return "wan-video"
        if "kling" in kl:
            return "kling"
        return "wan-video"
    if mode == "audio_speech":
        if "cartesia" in kl or "sonic" in kl:
            return "cartesia-sonic"
        if "tts-1" in kl or "gpt-4o-mini-tts" in kl:
            return "kokoro-82m"
        return "elevenlabs"
    return "whisper-large-v3-turbo"


def _extract_deprecations(litellm_data: dict[str, Any], today_iso: str) -> list[dict[str, Any]]:
    """Extracts and deduplicates real audio/video API deprecations from LiteLLM JSON."""
    priority_providers = {
        "openai",
        "vertex_ai-video-models",
        "vertex_ai",
        "fal_ai",
        "together_ai",
        "dashscope",
        "azure",
        "azure_ai",
        "elevenlabs",
    }
    raw_items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for key, val in sorted(litellm_data.items()):
        if not isinstance(val, dict):
            continue
        mode = val.get("mode")
        dep_date = val.get("deprecation_date")
        if mode not in ("video_generation", "audio_speech", "audio_transcription") or not dep_date:
            continue
        prov = str(val.get("litellm_provider") or "").strip()
        if prov not in priority_providers:
            continue
        # Clean noisy dated duplicates like -2025-03-20 if base model is already tracked
        base_name = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", key)
        dedup_key = (prov, base_name)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        sunset = str(dep_date)[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", sunset):
            continue
        status = "sunset" if sunset < today_iso else "upcoming"
        norm_prov = {
            "vertex_ai-video-models": "google_vertex",
            "vertex_ai": "google_vertex",
            "fal_ai": "fal",
            "together_ai": "together",
            "azure_ai": "azure",
        }.get(prov, prov)

        still_hosted: list[str] = []
        kl = key.lower()
        if "sora-2" in kl and norm_prov == "openai":
            still_hosted = ["azure"]
        elif "sonic-3" in kl and norm_prov == "together":
            still_hosted = ["cartesia"]
        elif "whisper-1" in kl and norm_prov == "openai":
            still_hosted = ["groq", "cloudflare"]

        slug_part = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")[:64]
        modality = "video" if mode == "video_generation" else ("voice_tts" if mode == "audio_speech" else "voice_stt")
        raw_items.append(
            {
                "id": f"{norm_prov}__{slug_part}",
                "provider_id": norm_prov,
                "model_name": key,
                "endpoint_id": key,
                "modality": modality,
                "announced_date": "Tracked via LiteLLM",
                "sunset_date": sunset,
                "status": status,
                "replacement_model_slug": _map_replacement(key, mode),
                "still_hosted_on": still_hosted,
                "source_url": str(val.get("deprecation_source") or LITELLM_COSTS_URL),
            }
        )

    # Sort upcoming soonest first, then recent sunsets
    upcoming = sorted([x for x in raw_items if x["status"] == "upcoming"], key=lambda x: (x["sunset_date"], x["model_name"]))
    sunsets = sorted([x for x in raw_items if x["status"] == "sunset"], key=lambda x: x["sunset_date"], reverse=True)
    return upcoming[:30] + sunsets[:15]


def _fetch_fal_overrides(
    routes: list[dict[str, Any]],
    fal_key: str,
    prev_routes_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[int, list[str]]:
    """Tier 1A: If FAL_KEY is present, query fal.ai Pricing API with LKG guards."""
    fal_routes = [r for r in routes if r["provider_id"] == "fal"]
    if not fal_routes:
        return 0, []
    endpoint_ids = sorted({r["endpoint_id"] for r in fal_routes})
    updated = 0
    warnings: list[str] = []
    prev_map = prev_routes_by_id or {}
    for i in range(0, len(endpoint_ids), 20):
        batch = endpoint_ids[i : i + 20]
        qs = urllib.parse.urlencode([("endpoint_id", eid) for eid in batch])
        url = f"{FAL_PRICING_API_URL}?{qs}"
        status, body, err = _fetch_bytes(url, headers={"Authorization": f"Key {fal_key}"}, timeout=15)
        if status != 200:
            msg = f"fal.ai Pricing API batch returned {status or err}; keeping LKG/LiteLLM fal_ai prices."
            print(f"[WARN] {msg}")
            warnings.append(msg)
            continue
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception as exc:
            msg = f"fal.ai Pricing API JSON parse error ({exc}); keeping LKG/LiteLLM fal_ai prices."
            print(f"[WARN] {msg}")
            warnings.append(msg)
            continue
        prices = payload.get("prices") or []
        by_eid = {p.get("endpoint_id"): p for p in prices if p.get("endpoint_id") and p.get("unit_price") is not None}
        for r in fal_routes:
            p = by_eid.get(r["endpoint_id"])
            if not p:
                continue
            unit_price = float(p["unit_price"])
            cand = dict(r)
            cand["raw_price_usd"] = round(unit_price, 6)
            cand["ingestion_type"] = "fal_api"
            try:
                if r["normalized_unit"] == "usd_per_min_video":
                    cand["normalized_price_usd"] = normalize_video_price(unit_price, "per_second") if unit_price > 0 else unit_price
                else:
                    cand["normalized_price_usd"] = normalize_voice_price(unit_price, "per_char") if unit_price > 0 else unit_price
            except ValueError as exc:
                msg = f"{r['route_id']}: fal_api invalid price ({exc}); kept LKG."
                print(f"   [WARN] {msg}")
                warnings.append(msg)
                continue
            prev_ref = prev_map.get(r["route_id"]) or r
            guarded, warn = apply_lkg_route_guard(cand, prev_ref)
            if warn:
                print(f"   [WARN] LKG guard (fal_api): {warn}")
                warnings.append(warn)
                continue
            if guarded is not None:
                r.update(guarded)
                updated += 1
    return updated, warnings


def main() -> int:
    API_RADAR_DIR.mkdir(parents=True, exist_ok=True)
    now_dt = dt.datetime.now(dt.timezone.utc)
    now_iso = now_dt.isoformat()
    today_iso = now_dt.strftime("%Y-%m-%d")

    # Load local models for cross-linking VRAM & commercial license safety
    local_by_slug: dict[str, dict[str, Any]] = {}
    if RADAR_DATA_JSON.exists():
        radar_data = json.loads(RADAR_DATA_JSON.read_text(encoding="utf-8"))
        for m in radar_data.get("models") or []:
            local_by_slug[m["slug"]] = m

    # Load prior routes for LKG fallback & price-change snapshot diffing
    prev_routes_list: list[dict[str, Any]] = []
    prev_routes_by_id: dict[str, dict[str, Any]] = {}
    if API_ROUTES_PATH.exists():
        try:
            prev_payload = json.loads(API_ROUTES_PATH.read_text(encoding="utf-8"))
            prev_routes_list = prev_payload.get("routes") or []
            for r in prev_routes_list:
                prev_routes_by_id[r["route_id"]] = r
        except Exception:
            pass

    # Load prior deprecations to detect newly added deprecations cleanly
    prev_deprecations: list[dict[str, Any]] = []
    prev_deps_by_id: dict[str, dict[str, Any]] = {}
    prev_deps_generated_at: str | None = None
    if API_DEPRECATIONS_PATH.exists():
        try:
            prev_dep_payload = json.loads(API_DEPRECATIONS_PATH.read_text(encoding="utf-8"))
            prev_deps_generated_at = (prev_dep_payload.get("meta") or {}).get("generated_at")
            prev_deprecations = prev_dep_payload.get("deprecations") or []
            for d in prev_deprecations:
                if d.get("id"):
                    prev_deps_by_id[d["id"]] = d
        except Exception:
            pass

    # Load prior Tier 2 hash cache
    prev_tier2_cache: dict[str, dict[str, Any]] = {}
    if TIER2_HASHES_PATH.exists():
        try:
            prev_t2 = json.loads(TIER2_HASHES_PATH.read_text(encoding="utf-8"))
            prev_tier2_cache = prev_t2.get("pages") or {}
        except Exception:
            pass

    lkg_warnings: list[str] = []

    # --- Tier 1B: LiteLLM Public Cost Map & Changelog ---
    print("-> Tier 1B: Fetching LiteLLM public pricing JSON...")
    ll_status, ll_bytes, ll_err = _fetch_bytes(LITELLM_COSTS_URL, timeout=25)
    litellm_data: dict[str, Any] = {}
    litellm_ok = False
    if ll_status == 200 and ll_bytes:
        try:
            litellm_data = json.loads(ll_bytes.decode("utf-8"))
            litellm_ok = True
            print(f"   Loaded {len(litellm_data):,} entries from LiteLLM JSON.")
        except Exception as exc:
            ll_err = f"JSON parse error: {exc}"

    if not litellm_ok:
        if prev_routes_by_id:
            print(
                f"[WARN] LiteLLM fetch failed ({ll_status} {ll_err}); keeping Last-Known-Good "
                f"{len(prev_routes_list)} routes and {len(prev_deprecations)} deprecations."
            )
            lkg_warnings.append(f"LiteLLM unavailable ({ll_status} {ll_err}): reused LKG dataset")
        else:
            print(f"[ERROR] Failed to fetch LiteLLM pricing JSON ({ll_status} {ll_err}) with no LKG cache.", file=sys.stderr)
            return 1

    cl_status, cl_bytes, _ = _fetch_bytes(LITELLM_CHANGELOG_URL, timeout=15)
    changelog_ok = cl_status == 200 and len(cl_bytes) > 0
    print(f"   LiteLLM changelog.xml: status={cl_status} ok={changelog_ok}")

    # Build normalized routes with per-route LKG guard
    api_routes: list[dict[str, Any]] = []
    if litellm_ok:
        for m_cfg in TRACKED_MODELS:
            modality = m_cfg["modality"]
            norm_unit = "usd_per_min_video" if modality == "video" else "usd_per_10min_voice"
            for r_cfg in m_cfg["routes"]:
                key = r_cfg["key"]
                route_id = f"{m_cfg['slug']}__{r_cfg['provider_id']}__{r_cfg['tier_key']}"
                prev_r = prev_routes_by_id.get(route_id)
                entry = litellm_data.get(key)
                candidate: dict[str, Any] | None = None
                if isinstance(entry, dict):
                    raw_price, raw_unit = _extract_raw_cost(entry, modality, r_cfg.get("cost_field"))
                    if raw_price is not None:
                        if r_cfg.get("raw_unit_override"):
                            raw_unit = r_cfg["raw_unit_override"]
                        try:
                            norm_price = (
                                normalize_video_price(raw_price, raw_unit)
                                if modality == "video"
                                else normalize_voice_price(raw_price, raw_unit)
                            ) if raw_price > 0 else float(raw_price)
                            endpoint_id = key[len("fal_ai/"):] if key.startswith("fal_ai/") else key
                            dep_date = str(entry.get("deprecation_date") or "")[:10] or None
                            candidate = {
                                "route_id": route_id,
                                "model_slug": m_cfg["slug"],
                                "tier_group": r_cfg.get("tier_group") or r_cfg["tier_key"],
                                "tier_group_label": r_cfg.get("tier_group_label") or r_cfg["tier_key"],
                                "provider_id": r_cfg["provider_id"],
                                "provider_label": PROVIDER_META.get(r_cfg["provider_id"], {}).get("label", r_cfg["provider_id"]),
                                "endpoint_id": endpoint_id,
                                "source_url": r_cfg.get("url") or PROVIDER_META.get(r_cfg["provider_id"], {}).get("default_url", LITELLM_COSTS_URL),
                                "ingestion_type": "litellm_json",
                                "raw_unit": raw_unit,
                                "raw_price_usd": round(raw_price, 6),
                                "resolution": r_cfg.get("res"),
                                "includes_audio": r_cfg.get("audio"),
                                "normalized_unit": norm_unit,
                                "normalized_price_usd": norm_price,
                                "min_monthly_commitment_usd": int(r_cfg.get("min_monthly", 0)),
                                "credits_expire": bool(r_cfg.get("credits_expire", False)),
                                "deprecation_date": dep_date,
                                "source_hash": None,
                                "last_verified_at": now_iso,
                            }
                        except ValueError as exc:
                            print(f"   [WARN] Invalid cost/unit for {key}: {exc}")
                    else:
                        print(f"   [WARN] No usable cost for LiteLLM key: {key}")
                else:
                    print(f"   [WARN] LiteLLM key missing: {key}")

                guarded, warn = apply_lkg_route_guard(candidate, prev_r)
                if warn:
                    print(f"   [WARN] LKG guard: {warn}")
                    lkg_warnings.append(warn)
                if guarded is not None:
                    api_routes.append(guarded)
    else:
        api_routes = [dict(r) for r in prev_routes_list]

    # --- Tier 1A: Optional fal.ai Pricing API ---
    fal_key = (os.getenv("FAL_KEY") or "").strip()
    fal_updated = 0
    if fal_key:
        print("-> Tier 1A: Querying fal.ai Pricing API with FAL_KEY...")
        fal_updated, fal_warns = _fetch_fal_overrides(api_routes, fal_key, prev_routes_by_id=prev_routes_by_id)
        lkg_warnings.extend(fal_warns)
        print(f"   Updated {fal_updated} fal.ai routes via live API.")
    else:
        print("-> Tier 1A: FAL_KEY not set — skipping live fal.ai API (using LiteLLM fal_ai entries).")

    # --- Tier 2: Numeric-only SHA-256 hash diffing on official pricing pages ---
    print(f"-> Tier 2: Checking numeric-only SHA-256 hashes ({TIER2_HASH_MODE}) for 6 official pricing pages...")
    tier2_results: dict[str, dict[str, Any]] = {}
    tier2_changed: list[str] = []
    for p in TIER2_PRICING_PAGES:
        pid = p["provider_id"]
        status, raw_html, err = _fetch_bytes(p["url"], timeout=12)
        prev = prev_tier2_cache.get(pid)
        if status == 200 and raw_html:
            new_hash, num_count = extract_pricing_numbers_hash(raw_html.decode("utf-8", errors="ignore"))
            res = evaluate_tier2_hash(prev, new_hash, now_iso, hash_mode=TIER2_HASH_MODE)
            res.update(
                {
                    "name": p["name"],
                    "url": p["url"],
                    "http_status": status,
                    "error": "",
                    "pricing_token_count": num_count,
                }
            )
            if res["changed"]:
                tier2_changed.append(pid)
            print(f"   {pid:12s}: HTTP {status} | tokens={num_count} | changed={res['changed']} | hash={new_hash[:12]}")
        else:
            res = build_tier2_skipped_entry(p, prev, status, err)
            print(f"   [WARN] {pid:12s}: SKIPPED ({err or status}) — kept prior hash without failing")
        tier2_results[pid] = res

    # Attach Tier 2 source_hash to matching direct routes
    for r in api_routes:
        t2 = tier2_results.get(r["provider_id"])
        if t2 and t2.get("source_hash"):
            r["source_hash"] = t2["source_hash"]

    # --- Append-only price snapshots (only when normalized_price_usd changes) ---
    new_snapshots: list[dict[str, Any]] = []
    for r in api_routes:
        prev = prev_routes_by_id.get(r["route_id"])
        if not prev:
            continue
        old_p = float(prev.get("normalized_price_usd") or 0)
        new_p = float(r.get("normalized_price_usd") or 0)
        if old_p > 0 and new_p > 0 and abs(new_p - old_p) >= 0.0001:
            pct = round(((new_p - old_p) / old_p) * 100.0, 2)
            new_snapshots.append(
                {
                    "route_id": r["route_id"],
                    "model_slug": r["model_slug"],
                    "provider_id": r["provider_id"],
                    "old_normalized_usd": old_p,
                    "new_normalized_usd": new_p,
                    "pct_change": pct,
                    "detected_at": now_iso,
                    "note": f"Automated sync detected {pct:+.2f}% change via {r['ingestion_type']}",
                }
            )
    if new_snapshots:
        with API_SNAPSHOTS_PATH.open("a", encoding="utf-8") as fh:
            for snap in new_snapshots:
                fh.write(json.dumps(snap) + "\n")
    elif not API_SNAPSHOTS_PATH.exists():
        API_SNAPSHOTS_PATH.write_text("", encoding="utf-8")

    # --- Roll up parent ApiModel records ---
    routes_by_model: dict[str, list[dict[str, Any]]] = {}
    for r in api_routes:
        routes_by_model.setdefault(r["model_slug"], []).append(r)

    api_models: list[dict[str, Any]] = []
    for m_cfg in TRACKED_MODELS:
        m_routes = routes_by_model.get(m_cfg["slug"], [])
        rollup = compute_model_rollup(m_routes)
        local_slug = m_cfg.get("local_alternative_slug")
        local_m = local_by_slug.get(local_slug or "", {})
        api_models.append(
            {
                "slug": m_cfg["slug"],
                "name": m_cfg["name"],
                "modality": m_cfg["modality"],
                "family": m_cfg["family"],
                "status": "active",
                "route_count": len(m_routes),
                "best_price_usd_normalized": rollup["best_price_usd_normalized"],
                "best_route_provider": rollup["best_route_provider"],
                "price_spread_pct": rollup["price_spread_pct"],
                "price_spread_label": rollup["price_spread_label"],
                "normalized_unit": "usd_per_min_video" if m_cfg["modality"] == "video" else "usd_per_10min_voice",
                "local_alternative_slug": local_slug,
                "min_local_vram_gb": local_m.get("min_vram_gb"),
                "local_commercial_status": local_m.get("commercial_status"),
                "last_verified_at": now_iso if litellm_ok else (prev_routes_list[0].get("last_verified_at") if prev_routes_list else now_iso),
            }
        )

    # --- Deprecations extracted directly from LiteLLM JSON (+ new-item event log) ---
    new_dep_events: list[dict[str, Any]] = []
    if litellm_ok:
        deprecations = _extract_deprecations(litellm_data, today_iso)
        for d in deprecations:
            prev_d = prev_deps_by_id.get(d["id"])
            if prev_deps_by_id and prev_d is None:
                d["first_seen_at"] = now_iso
                new_dep_events.append(
                    {
                        "event_id": f"dep__{d['id']}__{today_iso}",
                        "id": d["id"],
                        "provider_id": d["provider_id"],
                        "model_name": d["model_name"],
                        "modality": d["modality"],
                        "sunset_date": d["sunset_date"],
                        "status": d["status"],
                        "replacement_model_slug": d.get("replacement_model_slug"),
                        "source_url": d["source_url"],
                        "detected_at": now_iso,
                    }
                )
            else:
                d["first_seen_at"] = (prev_d or {}).get("first_seen_at") or prev_deps_generated_at or now_iso
    else:
        deprecations = prev_deprecations

    if new_dep_events:
        with API_DEPRECATION_EVENTS_PATH.open("a", encoding="utf-8") as fh:
            for ev in new_dep_events:
                fh.write(json.dumps(ev) + "\n")
    elif not API_DEPRECATION_EVENTS_PATH.exists():
        API_DEPRECATION_EVENTS_PATH.write_text("", encoding="utf-8")

    meta = {
        "generated_at": now_iso,
        "date": today_iso,
        "litellm_ok": litellm_ok,
        "changelog_ok": changelog_ok,
        "fal_api_used": bool(fal_key),
        "fal_routes_updated": fal_updated,
        "tier2_hash_mode": TIER2_HASH_MODE,
        "tier2_changed_providers": tier2_changed,
        "price_changes_detected": len(new_snapshots),
        "new_deprecations_detected": len(new_dep_events),
        "lkg_fallback_count": len(lkg_warnings),
    }

    API_MODELS_PATH.write_text(json.dumps({"meta": meta, "models": api_models}, indent=2) + "\n", encoding="utf-8")
    API_ROUTES_PATH.write_text(json.dumps({"meta": meta, "routes": api_routes}, indent=2) + "\n", encoding="utf-8")
    API_DEPRECATIONS_PATH.write_text(json.dumps({"meta": meta, "deprecations": deprecations}, indent=2) + "\n", encoding="utf-8")
    TIER2_HASHES_PATH.write_text(
        json.dumps(
            {
                "meta": meta,
                "pages": tier2_results,
                "runpod_gpu_baselines": RUNPOD_GPU_BASELINES,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        f"[API RADAR DONE] models={len(api_models)} | routes={len(api_routes)} | "
        f"deprecations={len(deprecations)} | new_deps={len(new_dep_events)} | "
        f"price_changes={len(new_snapshots)} | tier2_changed={len(tier2_changed)} | "
        f"lkg_fallbacks={len(lkg_warnings)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
