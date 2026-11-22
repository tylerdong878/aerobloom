-- Plant types and per-plant analyses: a bed grows one plant type from the catalog in
-- processing/src/aerobloom_processing/plants.py, which decides how its photos are analysed.
-- They replace the plant health score, which no model could give reliably across plants.

-- The plant type's key, such as 'tomato', instead of free text. The backend checks it
-- against the catalog; existing beds map to their type by name, or to 'other'.
alter table beds rename column crop to plant;
update beds set plant = coalesce(
    (
        -- The keys as of this migration; the catalog itself lives in code
        select key
        from unnest(array[
            'basil', 'bean', 'cucumber', 'flower', 'kale', 'lettuce', 'mint', 'parsley',
            'pepper', 'spinach', 'strawberry', 'tomato', 'zucchini'
        ]) as key
        -- Named as a word, singular or plural: "Cherry tomatoes", "Strawberries",
        -- "Bell pepper", "Green beans"
        where lower(plant) ~ ('\m(' || key || '(e?s)?|' || regexp_replace(key, 'y$', 'ies') || ')\M')
        -- The first one named, for a bed such as "Tomato & basil"
        order by position(regexp_replace(key, 'y$', '') in lower(plant))
        limit 1
    ),
    'other'
);

-- What the plant type's analyses measured in each photo, by analysis key: the metrics,
-- the regions they came from (such as each tomato) and a version, as
-- aerobloom_processing.models.AnalysisResult.
alter table inspections
    add column analyses jsonb not null default '{}',
    -- From the AprilTag in the photo; null when no tag was in view
    add column scale_mm_per_px real check (scale_mm_per_px > 0),
    drop column health_score,
    drop column findings;
