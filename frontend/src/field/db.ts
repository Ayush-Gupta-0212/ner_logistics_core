// The device's outbox (IndexedDB via Dexie). Reports and their photos live here until the server has them,
// across app restarts and days without signal. Keyed by client_uuid, the server's idempotency key.

import Dexie, { type Table } from "dexie";

export type SyncState = "QUEUED" | "SYNCING" | "SYNCED" | "FAILED";

export interface QueuedReport {
  client_uuid: string;
  type: string;
  impact: string;
  lon: number;
  lat: number;
  accuracy_m: number | null;
  location_source: "gps" | "map";
  captured_at: string; // device clock, ISO
  note: string;
  lang: string;
  created: number;
  state: SyncState;
  attempts: number;
  last_error: string;
  photo_state: "NONE" | "QUEUED" | "SYNCED";
  thumb: string | null; // small data URL for the list
  // filled in from the server
  server_id?: number;
  section_name?: string | null;
  disruption_status?: string | null;
  superseded?: boolean;
}

export interface QueuedPhoto {
  client_uuid: string;
  blob: Blob;
  exif_time: string | null;
  exif_lat: number | null;
  exif_lon: number | null;
  tz_offset_min: number;
}

class FieldDB extends Dexie {
  reports!: Table<QueuedReport, string>;
  photos!: Table<QueuedPhoto, string>;

  constructor() {
    super("ner-field");
    this.version(1).stores({ reports: "client_uuid, state, photo_state, created", photos: "client_uuid" });
  }
}

export const db = new FieldDB();

export function newUuid(): string {
  // crypto.randomUUID needs a secure context (https or localhost); a phone on http://<laptop-ip> doesn't have one.
  if (typeof crypto.randomUUID === "function") {
    try {
      return crypto.randomUUID();
    } catch {
      // fall through
    }
  }
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}
