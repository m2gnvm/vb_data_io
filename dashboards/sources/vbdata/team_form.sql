-- Every match of every team, with the opponent's name and the result.
select
    f.season_id,
    f.team_id,
    f.match_id,
    f.match_date,
    f.match_number_in_season,
    f.is_home,
    f.is_win,
    f.form_win_rate_last10,
    o.team_name as opponent_name,
    '/teams/' || f.opponent_team_id as opponent_link,
    r.score,
    -- scores from this team's point of view
    case when f.is_home then r.set_scores else r.set_scores_away_view end as set_scores,
    case when f.is_home then r.score else r.away_sets_won || ':' || r.home_sets_won end
        as team_score
from gold.mart_team_form as f
left join gold.bridge_team_season as o
    on o.season_id = f.season_id and o.team_id = f.opponent_team_id
left join gold.mart_match_results as r using (match_id)
