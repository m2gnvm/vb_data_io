-- When the data was last updated, shown in the footer of every page.
select
    max(_loaded_at) as last_loaded_at,
    (select max(match_date) from gold.fct_match) as last_match_date
from silver.silver_matches
