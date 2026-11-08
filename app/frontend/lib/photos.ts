// Getting photos ready for inspection uploads.

/** The backend shrinks to this anyway, and SAM 3 works at about 1000 px. */
const MAX_SIDE_PX = 1600;

/**
 * A copy of the photo at most 1600 px on its long side, upright, as JPEG. Keeps phone
 * uploads quick and under the dev proxy's body limit. Formats the browser can't decode
 * (HEIC in Chrome, say) go up unchanged for the backend to try.
 */
export async function shrinkPhoto(file: File): Promise<Blob> {
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    return file;
  }
  const scale = Math.min(1, MAX_SIDE_PX / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.type === "image/jpeg" && file.size < 3_000_000) {
    bitmap.close();
    return file;
  }
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob ?? file), "image/jpeg", 0.9));
}

export const isPhoto = (file: File) =>
  file.type.startsWith("image/") || /\.(jpe?g|png|webp|heic|bmp|tiff?)$/i.test(file.name);

/** The navigator names each photo after its waypoint: maps/<map>/inspections/<stamp>/bed_1.jpg. */
export const waypointOf = (fileName: string) => fileName.replace(/\.[^.]+$/, "");

/** The mission folder's stamp ("20261108-153000", the drone laptop's local time) as a date. */
export function flightTime(path: string): Date | null {
  const match = path.match(/(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})/);
  if (!match) return null;
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number);
  const date = new Date(year, month - 1, day, hour, minute, second);
  return Number.isNaN(date.getTime()) ? null : date;
}
