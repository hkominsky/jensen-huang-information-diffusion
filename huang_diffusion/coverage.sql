-- How completely each ticker's regular-hours bars are stored.
--
-- ``expected`` (session, ts) is a temporary table of every bar that should exist, filled by
-- coverage.py because SQLite has no time zones. One row comes back per ticker, least complete first.
WITH
tickers AS (
    SELECT DISTINCT ticker FROM {table}
),
slots AS (  -- every expected bar for every ticker, and whether it is stored
    SELECT t.ticker, e.session, e.ts, b.ts IS NOT NULL AS stored
    FROM tickers AS t
    CROSS JOIN expected AS e
    LEFT JOIN {table} AS b ON b.ticker = t.ticker AND b.ts = e.ts
),
numbered AS (  -- the count of stored bars so far stays the same through a run of missing ones
    SELECT *, SUM(stored) OVER (PARTITION BY ticker, session ORDER BY ts) AS run
    FROM slots
),
gaps AS (  -- each run of missing bars within a session, longest first for its ticker
    SELECT ticker, MIN(ts) AS gap_start, COUNT(*) AS gap_bars,
           ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY COUNT(*) DESC, MIN(ts)) AS place
    FROM numbered
    WHERE NOT stored
    GROUP BY ticker, session, run
),
sessions AS (  -- each session's share, least complete first for its ticker
    SELECT ticker, session, AVG(stored) AS share,
           ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY AVG(stored), session) AS place
    FROM slots
    GROUP BY ticker, session
),
totals AS (
    SELECT ticker, COUNT(*) AS expected, SUM(stored) AS stored, AVG(stored) AS share
    FROM slots
    GROUP BY ticker
)
SELECT t.ticker, t.expected, t.stored, t.share,
       s.session AS worst_session, s.share AS worst_share,
       COALESCE(g.gap_bars, 0) AS longest_gap_bars, g.gap_start
FROM totals AS t
JOIN sessions AS s ON s.ticker = t.ticker AND s.place = 1
LEFT JOIN gaps AS g ON g.ticker = t.ticker AND g.place = 1
ORDER BY t.share, t.ticker;
