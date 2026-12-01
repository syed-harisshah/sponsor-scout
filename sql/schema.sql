-- Sponsor Scout database (SQLite)
-- One table per "thing": creators, videos, view-count snapshots, comments, and a log of runs.

-- The 42 creators we track
CREATE TABLE IF NOT EXISTS channels (
    channel_id          TEXT PRIMARY KEY,
    handle              TEXT NOT NULL,
    name                TEXT,
    segment             TEXT,          -- consumer_tech | ai | productivity | developer
    country             TEXT,
    subscribers         INTEGER,       -- YouTube rounds this (e.g. 1,270,000)
    size_tier           TEXT,          -- big / mid / small
    uploads_playlist_id TEXT,
    collected_at        TEXT
);

-- Every upload in the 6-month window, including ones we later exclude (with the reason)
CREATE TABLE IF NOT EXISTS videos (
    video_id                    TEXT PRIMARY KEY,
    channel_id                  TEXT REFERENCES channels(channel_id),
    title                       TEXT,
    description                 TEXT,  -- where sponsors are usually named (Step 3)
    published_at                TEXT,
    duration_seconds            INTEGER,
    category_id                 TEXT,
    tags                        TEXT,  -- JSON list
    has_paid_product_placement  INTEGER,  -- 1/0: creator ticked YouTube's "paid promotion" box
    had_live_details            INTEGER,  -- 1 if it was a live stream or premiere
    included                    INTEGER,  -- 1 = long-form video used in the analysis
    exclusion_reason            TEXT,     -- e.g. 'short (<3 min)', 'live stream'
    collected_at                TEXT
);

-- View/like/comment counts at a moment in time (the API only gives current totals,
-- so we keep each snapshot with its timestamp)
CREATE TABLE IF NOT EXISTS video_stats (
    video_id      TEXT REFERENCES videos(video_id),
    captured_at   TEXT,
    views         INTEGER,
    likes         INTEGER,
    comment_count INTEGER,
    PRIMARY KEY (video_id, captured_at)
);

-- Top-level comments (YouTube's "most relevant" order). Author names are NOT stored.
CREATE TABLE IF NOT EXISTS comments (
    comment_id    TEXT PRIMARY KEY,
    video_id      TEXT REFERENCES videos(video_id),
    text          TEXT,
    like_count    INTEGER,
    reply_count   INTEGER,
    published_at  TEXT,
    collected_at  TEXT
);

-- Videos whose comments couldn't be collected (e.g. comments turned off)
CREATE TABLE IF NOT EXISTS comment_fetch_status (
    video_id  TEXT PRIMARY KEY REFERENCES videos(video_id),
    status    TEXT,   -- 'ok' | 'comments_disabled' | 'error'
    n_fetched INTEGER,
    note      TEXT
);

-- One row per collection run (for transparency: when, how long, how much quota)
CREATE TABLE IF NOT EXISTS collection_runs (
    run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT,
    finished_at   TEXT,
    window_days   INTEGER,
    channels      INTEGER,
    videos        INTEGER,
    comments      INTEGER,
    quota_units   INTEGER,
    notes         TEXT
);
