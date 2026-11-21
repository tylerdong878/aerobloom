// The bed looked at last in each garden, so Beds opens on it next time. Only a convenience:
// if storage is blocked (a private window), Beds just opens on the first bed.

const key = (gardenId: number) => `aerobloom-bed-${gardenId}`;

export function readLastBed(gardenId: number): number | null {
  try {
    const saved = Number(localStorage.getItem(key(gardenId)));
    return Number.isInteger(saved) && saved > 0 ? saved : null;
  } catch {
    return null;
  }
}

export function saveLastBed(gardenId: number, bedId: number) {
  try {
    localStorage.setItem(key(gardenId), String(bedId));
  } catch {
    // Not remembered; nothing else depends on it.
  }
}
