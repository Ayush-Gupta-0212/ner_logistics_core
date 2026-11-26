# WebSocket events (contract v1)

## Rooms

| URL | Who connects | Receives |
|---|---|---|
| `/ws/control-tower/` | Control tower screens (laptop, projector) | Everything below except driver-only events |
| `/ws/driver/{trip_id}/` | Driver view of the field PWA | `route.updated`, `alert.raised` for that trip |
| `/ws/echo/` | Phase 0 test only | Echoes what it is sent |

**Auth:** browsers can't set headers on a WebSocket, so the client first gets a short-lived ticket over REST and
connects with `?ticket=<ticket>`. (Phase 4. Until then the rooms are open on localhost.)

## Envelope

Every message from the server has the same shape:

```json
{
  "v": 1,
  "type": "section.status_changed",
  "seq": 1234,
  "ts": "2026-11-23T19:40:12+05:30",
  "sim_ts": "2026-07-14T02:40:00+05:30",
  "payload": {}
}
```

| Field | Meaning |
|---|---|
| `v` | Contract version. Bump only for breaking changes |
| `type` | Event type, from the table below |
| `seq` | Increases by 1 for every event the server publishes. A gap means the client missed something |
| `ts` | Real (wall-clock) time the event was published |
| `sim_ts` | Simulation time when a scenario is running, otherwise `null` |
| `payload` | Event-specific data |

## Rules

1. **Snapshot, then deltas.** On connect (and on every reconnect) the client calls `GET /api/snapshot/`, keeps its
   `seq`, then applies only events with a higher `seq`. If it sees a gap, it fetches the snapshot again.
2. **Publish after commit.** The server publishes inside `transaction.on_commit`, so a client that refetches after
   an event always sees the new data.
3. **Deltas only.** Events carry IDs and changed fields, never whole FeatureCollections.
4. **Positions are batched**: one `trip.positions` event per second per room, not one per truck.
5. **Alert text is translatable**: alerts send a `text_key` plus `params`, and the device renders the text in its language.

## Event types

| `type` | Payload | Sent when |
|---|---|---|
| `section.status_changed` | `section_id`, `status` (`OPEN`/`RESTRICTED`/`BLOCKED`), `restriction`, `reason`, `source`, `captured_at`, `disruption_id` | A status event becomes the section's current status |
| `disruption.opened` | `disruption_id`, `section_id`, `type`, `point`, `confidence`, `report_count`, `photo_url` | The first report for a new disruption arrives |
| `disruption.verified` | `disruption_id`, `verified_by`, `confidence` | Corroboration or a control-room user verifies it |
| `disruption.cleared` | `disruption_id`, `cleared_at` | The road is reported or marked clear |
| `trip.positions` | `fixes`: list of `{trip_id, lon, lat, heading, speed_kmh, progress, last_seen, predicted}` | Every second while trips move |
| `trip.rerouted` | `trip_id`, `label`, `kind` (`detour`: a road ahead closed · `resumed`: a holding truck can move again · `faster`: a road opened and a clearly faster route exists), `route` (geometry), `eta_min`, `delta_min`, `reason` (the closed section for `detour`, the newly used sections for `faster`), `delay_avoided_min`, `compute_ms` | A status change gives a truck a new route |
| `trip.stranded` | `trip_id`, `staging_point`, `reason` | No route to the destination exists |
| `risk.updated` | `valid_at`, `model_version`, `sections`: list of `{section_id, score, level}` | A risk run finishes |
| `access.updated` | `cut_off_settlements`, `cut_off_population`, `cut_off_facilities`, `changed_settlement_ids` | Accessibility is recomputed after a status change |
| `alert.raised` | `alert_id`, `severity` (`INFO`/`WARNING`/`CRITICAL`), `text_key`, `params`, `section_id`, `trip_ids` | Anything a person should look at |
| `scenario.tick` | `scenario`, `step`, `of_steps`, `speed` | The presenter advances the scenario |
| `route.updated` (driver room) | Same as `trip.rerouted`, for one trip | The driver's route changes |
