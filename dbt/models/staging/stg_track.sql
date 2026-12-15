-- Staging: one view per raw table. Source names are kept where they are clear. Nothing is masked. Never served.
select
    track_id,
    name as track_name,  -- "name" clashes with genre.name when the two tables are joined
    genre_id,
    composer,
    milliseconds as duration_milliseconds,  -- a unit is not a name
    unit_price
from {{ ref('raw_track') }}
