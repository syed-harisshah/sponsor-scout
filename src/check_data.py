"""Data-quality report for the collected data. Run after collect.py.

Run:  .venv/bin/python src/check_data.py
"""

import pandas as pd

from db import connect


def q(conn, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn)


def main():
    conn = connect()
    pd.set_option("display.width", 140)

    print("=== 1. Totals ===")
    print(q(conn, """
        SELECT (SELECT COUNT(*) FROM channels) AS creators,
               (SELECT COUNT(*) FROM videos) AS uploads,
               (SELECT COUNT(*) FROM videos WHERE included=1) AS long_form,
               (SELECT COUNT(*) FROM comments) AS comments,
               (SELECT SUM(quota_units) FROM collection_runs) AS quota_units_logged
    """).to_string(index=False))

    print("\n=== 2. Why uploads were excluded ===")
    print(q(conn, """SELECT COALESCE(exclusion_reason,'(included: long-form)') AS reason, COUNT(*) AS n
                     FROM videos GROUP BY 1 ORDER BY n DESC""").to_string(index=False))

    print("\n=== 3. Long-form videos per segment ===")
    print(q(conn, """
        SELECT c.segment, COUNT(DISTINCT c.channel_id) AS creators, COUNT(*) AS long_form_videos,
               ROUND(1.0*COUNT(*)/COUNT(DISTINCT c.channel_id),1) AS per_creator,
               SUM(v.has_paid_product_placement) AS paid_flag_ticked
        FROM videos v JOIN channels c USING(channel_id) WHERE v.included=1
        GROUP BY 1 ORDER BY 3 DESC""").to_string(index=False))

    print("\n=== 4. Creators with few long-form videos (<6 = weak baseline) ===")
    few = q(conn, """SELECT c.handle, c.segment, SUM(v.included) AS long_form
                     FROM channels c LEFT JOIN videos v USING(channel_id)
                     GROUP BY 1,2 HAVING long_form < 6 ORDER BY long_form""")
    print(few.to_string(index=False) if len(few) else "  none")

    print("\n=== 5. Comments ===")
    print(q(conn, """SELECT status, COUNT(*) AS videos, SUM(n_fetched) AS comments
                     FROM comment_fetch_status GROUP BY 1""").to_string(index=False))
    print(q(conn, """SELECT MIN(n_fetched) AS min_per_video, ROUND(AVG(n_fetched),1) AS avg_per_video,
                            MAX(n_fetched) AS max_per_video,
                            SUM(n_fetched < 100) AS videos_with_under_100
                     FROM comment_fetch_status WHERE status='ok'""").to_string(index=False))
    print(q(conn, """SELECT SUM(text IS NULL OR TRIM(text)='') AS empty_comments FROM comments""").to_string(index=False))

    print("\n=== 6. Stats oddities (long-form) ===")
    print(q(conn, """
        SELECT SUM(s.views = 0) AS zero_views,
               SUM(s.likes IS NULL) AS likes_hidden,
               SUM(s.comment_count IS NULL) AS comment_count_hidden,
               SUM(julianday(s.captured_at) - julianday(v.published_at) < 14) AS younger_than_14_days
        FROM videos v JOIN video_stats s ON s.video_id = v.video_id
          AND s.captured_at = (SELECT MAX(captured_at) FROM video_stats WHERE video_id = v.video_id)
        WHERE v.included=1""").to_string(index=False))  # latest snapshot only

    print("\n=== 7. Date range of long-form videos ===")
    print(q(conn, """SELECT MIN(date(published_at)) AS earliest, MAX(date(published_at)) AS latest
                     FROM videos WHERE included=1""").to_string(index=False))


if __name__ == "__main__":
    main()
