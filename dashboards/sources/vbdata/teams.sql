-- One row per team with its latest name, for team pages.
select team_id, team_name, '/teams/' || team_id as team_link
from gold.dim_team
