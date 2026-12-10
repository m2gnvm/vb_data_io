---
title: PlusLiga
---

```sql seasons
select season_id, season_name from vbdata.seasons order by start_year desc
```

<Dropdown data={seasons} name=season value=season_id label=season_name title="Season" />

```sql kpis
select
    count(*) as matches,
    sum(home_sets_won + away_sets_won) as sets,
    avg(went_to_tiebreak::int) as tiebreak_rate,
    avg(attendance) as avg_attendance,
    avg(home_points + away_points) as points_per_match
from vbdata.match_results
where season_id = '${inputs.season.value}'
```

<BigValue data={kpis} value=matches title="Matches played" />
<BigValue data={kpis} value=sets title="Sets played" />
<BigValue data={kpis} value=tiebreak_rate title="Went to a 5th set" fmt=pct0 />
<BigValue data={kpis} value=points_per_match title="Rally points per match" fmt=num0 />
<BigValue data={kpis} value=avg_attendance title="Average attendance" fmt=num0 />

## Standings

Regular season. PlusLiga ranks by table points (3:0 and 3:1 earn 3 points, 3:2 earns 2, 2:3 earns 1), then wins, set ratio and point ratio.

```sql standings
select
    position,
    team_name,
    matches_played,
    wins,
    losses,
    league_points,
    cast(sets_won as integer) || ':' || cast(sets_lost as integer) as sets,
    set_ratio,
    point_ratio,
    team_link
from vbdata.standings
where season_id = '${inputs.season.value}'
order by position
```

<DataTable data={standings} link=team_link rows=all emptySet=pass emptyMessage="No data for this selection">
    <Column id=position title="#" />
    <Column id=team_name title="Team" />
    <Column id=matches_played title="M" />
    <Column id=wins title="W" />
    <Column id=losses title="L" />
    <Column id=league_points title="Pts" contentType=colorscale />
    <Column id=sets title="Sets" />
    <Column id=set_ratio title="Set ratio" fmt=num2 />
    <Column id=point_ratio title="Point ratio" fmt=num3 />
</DataTable>

## Table race

```sql race
select round, team_name, league_points, position
from vbdata.standings_by_round
where season_id = '${inputs.season.value}'
order by round, position
```

<LineChart
    data={race}
    x=round
    y=league_points
    series=team_name
    title="Table points after each round"
    xAxisTitle="Round"
    yAxisTitle="Points" emptySet=pass emptyMessage="No data for this selection" />

<LineChart
    data={race}
    x=round
    y=position
    series=team_name
    title="Position after each round (1 = top)"
    xAxisTitle="Round"
    yAxisTitle="Position"
    echartsOptions={{yAxis: {inverse: true, min: 1}}} emptySet=pass emptyMessage="No data for this selection" />

## Latest results

```sql latest
select match_date, home_team_name, score, away_team_name, set_scores, mvp_name, home_link
from vbdata.match_results
where season_id = '${inputs.season.value}'
order by match_date desc, start_time desc
limit 10
```

<DataTable data={latest} rows=10 emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="d mmm yyyy" />
    <Column id=home_team_name title="Home" />
    <Column id=score title="Score" align=center />
    <Column id=away_team_name title="Away" />
    <Column id=set_scores title="Sets" />
    <Column id=mvp_name title="MVP" />
</DataTable>

[All results and fixtures →](/matches)

```sql upcoming
select match_date, start_time, kickoff_local, is_time_confirmed, team_a_name, team_b_name, phase_label
from vbdata.fixtures
where season_id = '${inputs.season.value}'
order by match_date, start_time
limit 10
```

{#if upcoming.length > 0}

## Upcoming matches

<DataTable data={upcoming} rows=10 emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="ddd d mmm yyyy" />
    <Column id=kickoff_local title="Time" />
    <Column id=team_a_name title="Team" />
    <Column id=team_b_name title="Team" />
    <Column id=phase_label title="Phase" />
</DataTable>

Times are Polish local time. An empty time means PLS hasn't confirmed the hour yet (usually about two weeks ahead).

{/if}

```sql status
select last_loaded_at, last_match_date from vbdata.data_status
```

<small>Data as of <Value data={status} column=last_loaded_at fmt="d mmm yyyy HH:MM" /> UTC · latest match <Value data={status} column=last_match_date fmt="d mmm yyyy" /> · source: plusliga.pl (private, non-commercial analysis)</small>
