-- Staging: one view per raw table. Source names are kept where they are clear. Nothing is masked. Never served.
select
    genre_id,
    name as genre_name  -- "name" clashes with track.name when the two tables are joined
from {{ ref('raw_genre') }}
