---
title: Matches
---

```sql leagues
select distinct competition_id, competition_name, league_order from vbdata.seasons order by league_order
```

```sql seasons
-- seasons of the selected league; the value is the start year, so switching
-- league keeps the chosen year when that league has it
select start_year, season_years
from vbdata.seasons
where competition_id = '${inputs.league.value}'
order by start_year desc
```

```sql team_options
select distinct team_id, team_name
from vbdata.team_season_stats
where season_id = (select season_id from ${selected})
order by team_name
```

<Dropdown data={leagues} name=league value=competition_id label=competition_name title="League" order="league_order" />
<Dropdown data={seasons} name=season value=start_year label=season_years title="Season" order="start_year desc" />

```sql selected
-- The season shown: the chosen year if this league has it, otherwise the
-- league's latest season (switching league keeps a valid selection).
select s.season_id, s.competition_name || ' ' || s.season_years as label
from vbdata.seasons as s
where s.competition_id = '${inputs.league.value}'
    and s.start_year = coalesce(
        (select start_year from ${seasons}
            where cast(start_year as integer) = try_cast('${inputs.season.value}' as integer)),
        (select max(start_year) from ${seasons})
    )
```

Showing **<Value data={selected} column=label />**

<Dropdown data={team_options} name=team value=team_id label=team_name title="Team">
    <DropdownOption value="%" valueLabel="All teams" />
</Dropdown>

```sql results
select *
from vbdata.match_results
where season_id = (select season_id from ${selected})
    and (home_team_id like '${inputs.team.value}' or away_team_id like '${inputs.team.value}')
order by match_date desc, start_time desc
```

```sql summary
select
    count(*) as matches,
    avg(went_to_tiebreak::int) as tiebreak_rate,
    avg(duration_minutes) as avg_minutes,
    avg((home_sets_won > away_sets_won)::int) as home_win_rate
from ${results}
```

<BigValue data={summary} value=matches title="Matches" />
<BigValue data={summary} value=home_win_rate title="Home wins" fmt=pct0 />
<BigValue data={summary} value=tiebreak_rate title="5-set matches" fmt=pct0 />
<BigValue data={summary} value=avg_minutes title="Average length (min)" fmt=num0 />

## Results

<DataTable data={results} rows=20 search=true emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="d mmm yyyy" />
    <Column id=phase title="Phase" />
    <Column id=round title="Round" />
    <Column id=home_team_name title="Home" />
    <Column id=score title="Score" align=center />
    <Column id=away_team_name title="Away" />
    <Column id=set_scores title="Sets" />
    <Column id=mvp_name title="MVP" />
    <Column id=attendance title="Attendance" fmt=num0 />
    <Column id=venue_name title="Venue" />
</DataTable>

```sql fixtures
select *
from vbdata.fixtures
where not is_placeholder
    and season_id = (select season_id from ${selected})
    and (team_a_id like '${inputs.team.value}' or team_b_id like '${inputs.team.value}')
order by match_date, start_time
```

{#if fixtures.length > 0}

## Fixtures

<DataTable data={fixtures} rows=20 emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="ddd d mmm yyyy" />
    <Column id=kickoff_local title="Time" />
    <Column id=team_a_name title="Team" />
    <Column id=team_b_name title="Team" />
    <Column id=phase_label title="Phase" />
</DataTable>

{/if}

```sql attendance
select home_team_name as team, avg(attendance) as avg_attendance
from ${results}
where attendance is not null
group by 1
order by 2 desc
```

## Average home attendance

<BarChart data={attendance} x=team y=avg_attendance swapXY=true fmt=num0 sort=false emptySet=pass emptyMessage="No data for this selection" />
