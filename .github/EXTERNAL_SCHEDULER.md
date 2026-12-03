# Scheduler-independent publishing

The Reel workflow has three entry paths:

1. GitHub Actions cron (primary): 19:07 IST / 13:37 UTC.
2. External scheduler via `repository_dispatch` (fallback): recommended 19:20 IST / 13:50 UTC.
3. GitHub Actions **Run workflow** (manual recovery).

The Video workflow supports manual dispatch and an external `scheduled-video`
repository-dispatch event. It has no GitHub cron configured by default.

## Configure the external fallback

Use a scheduler independent of GitHub Actions (for example, cron-job.org,
a small server cron, or another uptime scheduler) to send this request daily
at 13:50 UTC (19:20 IST):

```http
POST https://api.github.com/repos/rohityawalkar04/doc-site/dispatches
Accept: application/vnd.github+json
Authorization: Bearer <FINE_GRAINED_TOKEN>
X-GitHub-Api-Version: 2022-11-28
Content-Type: application/json

{
  "event_type": "scheduled-reel",
  "client_payload": {
    "count": 6,
    "mode": "publish"
  }
}
```

For a video fallback, use `"event_type": "scheduled-video"` and a suitable
count (normally 1).

Create a fine-grained GitHub token restricted to this repository with
**Contents: read and write** permission, and store it only in the external
scheduler's encrypted secret store. Do not commit it to this repository or
put it in a workflow file. Rotate it if it is ever exposed.

## Duplicate-run protection

Both workflows use the same Actions concurrency group because they share the
published ledger and YouTube channel. Scheduled and external-fallback events
also pass `--once-per-day`; if the primary cron already published that day's
batch, the fallback exits without publishing another batch. Manual
`workflow_dispatch` intentionally does not use that daily guard.

## Recovery and limitations

- If GitHub cron is delayed or dropped, the independent external scheduler can
  dispatch the workflow.
- If the external scheduler is also unavailable, open **Actions → reel → Run
  workflow** and select count/mode. This is the human recovery path.
- The external scheduler is not provisioned by this repository change. It must
  be configured separately with the request above.
- This fallback improves trigger reliability; it cannot guarantee publishing
  when GitHub Actions, YouTube, OAuth credentials, API quota, or AI-provider
  services are unavailable.
