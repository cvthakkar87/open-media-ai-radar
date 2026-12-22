-- Open Voice & Video AI Radar — Supabase / PostgreSQL Schema
-- 4-Agent Autonomous Pipeline: Scout -> Repo/Hardware/License Analyst -> Central QA Gate -> Synthesizer

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Canonical Voice, Audio & Video Model Catalog
CREATE TABLE IF NOT EXISTS models (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    organization TEXT NOT NULL,
    category TEXT NOT NULL,           -- Text-to-Speech, Voice Cloning, Speech-to-Text, Speech-to-Speech, Video Generation
    replaces_saas TEXT,               -- e.g., "ElevenLabs", "Sora / Runway", "Deepgram"
    summary TEXT NOT NULL,
    github_repo TEXT,
    huggingface_id TEXT,
    paper_url TEXT,
    release_date DATE,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Commercial / Geo Licensing & "My Hardware" Compatibility Matrix
CREATE TABLE IF NOT EXISTS model_specs (
    model_id UUID PRIMARY KEY REFERENCES models(id) ON DELETE CASCADE,
    code_license TEXT NOT NULL,
    weights_license TEXT NOT NULL,
    commercial_status TEXT NOT NULL,  -- commercial_safe, geo_or_revenue_cap, split_non_commercial, archived_non_commercial
    geo_restrictions TEXT,            -- e.g., "None", "Excludes EU/UK/South Korea"
    license_notes TEXT,
    min_vram_gb INTEGER NOT NULL DEFAULT 0,   -- 0 = CPU / Apple Silicon unified memory friendly
    recommended_vram_gb INTEGER NOT NULL DEFAULT 0,
    mac_ram_gb INTEGER NOT NULL DEFAULT 8,    -- Minimum Apple Silicon unified memory
    cloud_gpu_tier TEXT,                      -- e.g., "CPU / $0", "1x RTX 4090 (~$0.35/hr)", "1x A100/H100"
    supports_comfyui BOOLEAN NOT NULL DEFAULT FALSE,
    supports_streaming BOOLEAN NOT NULL DEFAULT FALSE,
    supports_cloning BOOLEAN NOT NULL DEFAULT FALSE,
    supports_synced_audio BOOLEAN NOT NULL DEFAULT FALSE,
    languages_count TEXT,
    last_verified_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Daily Time-Series Momentum Snapshots (GitHub + Hugging Face)
CREATE TABLE IF NOT EXISTS model_metrics_daily (
    id BIGSERIAL PRIMARY KEY,
    model_id UUID NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    snapshot_date DATE NOT NULL DEFAULT CURRENT_DATE,
    github_stars INTEGER DEFAULT 0,
    github_forks INTEGER DEFAULT 0,
    github_last_push TIMESTAMPTZ,
    hf_downloads_30d INTEGER DEFAULT 0,
    hf_likes INTEGER DEFAULT 0,
    momentum_score NUMERIC(6,2) DEFAULT 0,
    UNIQUE (model_id, snapshot_date)
);

-- 4. Daily arXiv Audio / Video Paper Discoveries (Agent 1)
CREATE TABLE IF NOT EXISTS paper_discoveries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_id TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    authors TEXT,
    published_date DATE,
    source TEXT NOT NULL,             -- arXiv cs.SD / cs.CV / eess.AS
    detected_category TEXT,
    paper_url TEXT NOT NULL,
    abstract_snippet TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Central Authority QA Audit Log (Agent 3)
CREATE TABLE IF NOT EXISTS qa_audit_log (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL,
    entity_slug TEXT NOT NULL,
    verdict TEXT NOT NULL,            -- APPROVED, FLAGGED_LICENSE_TRAP, WARNING_STALE, REJECTED_UNVERIFIED
    checks_passed INTEGER NOT NULL DEFAULT 0,
    checks_failed INTEGER NOT NULL DEFAULT 0,
    evidence_summary TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_media_models_cat ON models(category);
CREATE INDEX IF NOT EXISTS idx_media_specs_vram ON model_specs(min_vram_gb);
CREATE INDEX IF NOT EXISTS idx_media_specs_comm ON model_specs(commercial_status);
CREATE INDEX IF NOT EXISTS idx_media_metrics_date ON model_metrics_daily(snapshot_date DESC);
