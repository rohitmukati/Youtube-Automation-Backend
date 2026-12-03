# YouTube quota and the daily units budget

## What Google gives (per Google Cloud project, all users together)

Source: developers.google.com/youtube/v3/determine_quota_cost (checked 2026-12-01).
Daily quotas reset at **midnight Pacific Time**.

| Bucket | Default per day | What uses it |
|---|---|---|
| General pool | 10,000 units | every other Data API call |
| `videos.insert` | 100 calls (own bucket since 2026-06-01) | one video upload to one channel |
| `search.list` | 100 calls | not used by this app |

Costs from the general pool: `channels.list`, `playlistItems.list`, `videos.list`,
`commentThreads.list` = 1 unit each; `thumbnails.set` = **50 units**.
The YouTube **Analytics** API is separate (check its quota in Google Cloud Console).

More quota: complete the YouTube API Services audit and send the quota extension form.

## What the app does about it

Two counters, kept apart:

| Counter | Limit | Table | Counts |
|---|---|---|---|
| Uploads | **100 per user per day** (`yt_upload_daily_limit`) | `yt_upload_quota_days` | one per video per channel (`videos.insert`) |
| Analytics Data API units | **9000 per user per day** (`YT_DATA_UNITS_DAILY_LIMIT`) | `yt_api_unit_days` | Sync (channel + videos) and comments |

Uploads never use the Analytics units and the Analytics never use the upload count: a user
who used up one can still use the other. (Upload thumbnails cost 50 units at Google; they are
not counted in the Analytics units.)

* Analytics units are reserved with one atomic UPDATE **before** the calls, so two workers
  cannot spend the same units; unused reserved units (a page that did not exist) are given
  back.
* When the Analytics budget is used up: "Sync now" answers 429 `data_quota_exceeded` with the
  time left, "Sync all" skips the channels with result `daily_limit`, and a running Sync stops
  with the same message. It resets at midnight Pacific Time.

### Light Sync and full refresh

| | Calls | Units |
|---|---|---|
| Light Sync (most of them) | channel info + new videos (playlist read newest first, stops at the first known video) + `videos.list` for the new and the newest 100 videos | ~4, whatever the channel size |
| Full refresh (first Sync, then at most once per 20 h) | whole uploads playlist + `videos.list` for all videos; deleted videos are removed | 1 + 2 x ceil(videos / 50), up to 81 |

The full refresh is due when a channel has no videos stored, or its least recently
refreshed video is older than `yt_analytics_full_refresh_seconds` (20 h). No extra column is
needed: it is read from `yt_videos.stats_synced_at`.

Worst case, 45 channels x 2,000 videos, Sync every 3 hours (8 a day):
before 45 x 8 x 81 = 29,160 units; now 45 x (7 x 4 + 81) = 4,905 units.

### Analytics reports (the 36 calls)

A Sync asks YouTube for a report again only when the stored one is older than
`yt_analytics_report_min_refresh_seconds` (20 h). The numbers change once a day, so a second
Sync on the same day makes no Analytics calls. A report YouTube failed to build is not asked
again for `yt_analytics_failure_retry_seconds` (6 h), a Sync included.

## Settings

```
YT_DATA_UNITS_DAILY_LIMIT=9000
```
(`yt_analytics_*` values are fixed in `app/config.py`.)

## Not covered yet

* Google's limits are per project (10,000 units, 100 uploads) for all users together, ours are
  per user. With many users the per-user limits have to be lower, or the quota extended.
