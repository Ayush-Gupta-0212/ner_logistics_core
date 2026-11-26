// Photos: read the camera's EXIF (time, GPS) before compressing, because re-encoding drops it. The server
// checks that the photo was taken near the report's time and place (apps/incidents/services.check_photo).

export interface Exif {
  time: string | null; // "YYYY:MM:DD HH:MM:SS", camera local time
  lat: number | null;
  lon: number | null;
}

/** Minimal JPEG EXIF reader: DateTimeOriginal (or DateTime) and GPS position. */
export async function readExif(file: Blob): Promise<Exif> {
  const out: Exif = { time: null, lat: null, lon: null };
  try {
    const view = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
    if (view.getUint16(0) !== 0xffd8) return out;
    let pos = 2;
    while (pos + 4 < view.byteLength) {
      const marker = view.getUint16(pos);
      const size = view.getUint16(pos + 2);
      if (marker === 0xffe1 && view.getUint32(pos + 4) === 0x45786966) return parseTiff(view, pos + 10, out);
      if ((marker & 0xff00) !== 0xff00) break;
      pos += 2 + size;
    }
  } catch {
    // not a JPEG or truncated: no metadata
  }
  return out;
}

function parseTiff(view: DataView, tiff: number, out: Exif): Exif {
  const little = view.getUint16(tiff) === 0x4949;
  const u16 = (o: number) => view.getUint16(o, little);
  const u32 = (o: number) => view.getUint32(o, little);
  const ascii = (o: number, n: number) => {
    let s = "";
    for (let i = 0; i < n - 1; i++) s += String.fromCharCode(view.getUint8(o + i));
    return s;
  };
  const entries = (ifd: number) => {
    const map = new Map<number, number>(); // tag -> entry offset
    const n = u16(ifd);
    for (let i = 0; i < n; i++) map.set(u16(ifd + 2 + i * 12), ifd + 2 + i * 12);
    return map;
  };
  const value = (entry: number) => tiff + u32(entry + 8);
  const rational = (o: number) => u32(o) / (u32(o + 4) || 1);
  const dms = (entry: number) => {
    const o = value(entry);
    return rational(o) + rational(o + 8) / 60 + rational(o + 16) / 3600;
  };

  const ifd0 = entries(tiff + u32(tiff + 4));
  if (ifd0.has(0x0132)) out.time = ascii(value(ifd0.get(0x0132)!), 20);
  if (ifd0.has(0x8769)) {
    const exif = entries(tiff + u32(ifd0.get(0x8769)! + 8));
    if (exif.has(0x9003)) out.time = ascii(value(exif.get(0x9003)!), 20);
  }
  if (ifd0.has(0x8825)) {
    const gps = entries(tiff + u32(ifd0.get(0x8825)! + 8));
    if (gps.has(2) && gps.has(4)) {
      const latRef = String.fromCharCode(view.getUint8(gps.get(1)! + 8));
      const lonRef = String.fromCharCode(view.getUint8(gps.get(3)! + 8));
      out.lat = dms(gps.get(2)!) * (latRef === "S" ? -1 : 1);
      out.lon = dms(gps.get(4)!) * (lonRef === "W" ? -1 : 1);
    }
  }
  return out;
}

/** Resize to at most `max` px and re-encode as JPEG (~150-300 KB), plus a small thumbnail data URL. */
export async function compress(file: Blob, max = 1280): Promise<{ blob: Blob; thumb: string }> {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" } as ImageBitmapOptions);
  const draw = (limit: number) => {
    const scale = Math.min(1, limit / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return canvas;
  };
  const big = draw(max);
  const blob = await new Promise<Blob>((resolve, reject) =>
    big.toBlob((b) => (b ? resolve(b) : reject(new Error("Could not encode the photo"))), "image/jpeg", 0.75),
  );
  const thumb = draw(160).toDataURL("image/jpeg", 0.6);
  bitmap.close();
  return { blob, thumb };
}
