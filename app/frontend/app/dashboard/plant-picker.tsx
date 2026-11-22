"use client";

import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxList,
} from "@/components/ui/combobox";
import { type PlantTypeInfo, plantsListPlantTypes } from "@/lib/client";

import { useFetch } from "./use-fetch";

/**
 * Search the plant types a bed can grow and pick one. The plant type decides what the
 * drone's photos of the bed are analysed for, so that's shown under the picker.
 */
export function PlantPicker({
  id,
  value,
  onChange,
}: {
  id: string;
  /** The chosen plant type's key, or "" for none yet. */
  value: string;
  onChange: (key: string) => void;
}) {
  const plants = useFetch(() => plantsListPlantTypes(), []);
  const chosen = plants.data?.find((plant) => plant.key === value) ?? null;

  return (
    <>
      <Combobox
        items={plants.data ?? []}
        value={chosen}
        onValueChange={(plant: PlantTypeInfo | null) => plant && onChange(plant.key)}
        itemToStringLabel={(plant: PlantTypeInfo) => plant.name}
        isItemEqualToValue={(plant: PlantTypeInfo, other: PlantTypeInfo) => plant.key === other.key}
      >
        <ComboboxInput
          id={id}
          className="w-full"
          placeholder={plants.data ? "Search plants" : "Loading plants…"}
          disabled={!plants.data}
        />
        <ComboboxContent>
          <ComboboxEmpty>Not listed? Choose Other.</ComboboxEmpty>
          <ComboboxList>
            {(plant: PlantTypeInfo) => (
              <ComboboxItem key={plant.key} value={plant}>
                {plant.name}
              </ComboboxItem>
            )}
          </ComboboxList>
        </ComboboxContent>
      </Combobox>
      <p className="text-xs text-muted-foreground">
        {plants.error ??
          (chosen
            ? `Its photos are measured for ${listOf(chosen.analyses.map((a) => a.label.toLowerCase()))}.`
            : "Decides what the drone's photos of this bed are measured for.")}
      </p>
    </>
  );
}

/** "a", "a and b", "a, b and c" */
function listOf(items: string[]) {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}
