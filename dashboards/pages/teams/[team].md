---
title: Team
---

```sql team
select team_id, team_name from vbdata.teams where team_id = '${params.team}'
```

# {team[0].team_name}

```sql team_leagues
-- leagues this club played in (several after a promotion or relegation)
select distinct s.competition_id, s.competition_name, s.league_order
from vbdata.team_season_stats as t
join vbdata.seasons as s using (season_id)
where t.team_id = '${params.team}'
order by s.league_order
```

```sql team_seasons
select s.start_year, s.season_years
from vbdata.team_season_stats as t
join vbdata.seasons as s using (season_id)
where t.team_id = '${params.team}' and s.competition_id = '${inputs.league.value}'
order by s.start_year desc
```

A club keeps one identity across leagues: after a promotion or relegation its
PlusLiga and 1. Liga seasons appear here together.

<Dropdown data={team_leagues} name=league value=competition_id label=competition_name title="League" order="league_order" />
<Dropdown data={team_seasons} name=season value=start_year label=season_years title="Season" order="start_year desc" />

```sql selected
-- The season shown: the chosen year if this league has it, otherwise the
-- league's latest season (switching league keeps a valid selection).
select s.season_id, s.competition_name || ' ' || s.season_years as label
from vbdata.seasons as s
where s.competition_id = '${inputs.league.value}'
    and s.start_year = coalesce(
        (select start_year from ${team_seasons}
            where cast(start_year as integer) = try_cast('${inputs.season.value}' as integer)),
        (select max(start_year) from ${team_seasons})
    )
```

Showing **<Value data={selected} column=label />**

```sql summary
select
    t.*,
    st.position,
    st.league_points
from vbdata.team_season_stats as t
left join vbdata.standings as st using (season_id, team_id)
where t.team_id = '${params.team}' and t.season_id = (select season_id from ${selected})
```

<BigValue data={summary} value=position title="Table position" />
<BigValue data={summary} value=league_points title="Table points" />
<BigValue data={summary} value=wins title="Wins" />
<BigValue data={summary} value=losses title="Losses" />
<BigValue data={summary} value=attack_efficiency title="Attack efficiency" fmt=pct1 />
<BigValue data={summary} value=positive_reception_pct title="Positive reception" fmt=pct0 />

## Position through the season

```sql race
select round, position, league_points
from vbdata.standings_by_round
where team_id = '${params.team}' and season_id = (select season_id from ${selected})
order by round
```

<LineChart
    data={race}
    x=round
    y=position
    title="Table position after each round (1 = top)"
    xAxisTitle="Round"
    yAxisTitle="Position"
    markers=true
    echartsOptions={{yAxis: {inverse: true, min: 1}}} emptySet=pass emptyMessage="No data for this selection" />

## Compared with the league average

```sql versus
with league as (
    select
        avg(attack_efficiency) as attack_efficiency,
        avg(serve_efficiency) as serve_efficiency,
        avg(positive_reception_pct) as positive_reception_pct,
        avg(attack_kill_pct) as attack_kill_pct,
        avg(opp_attack_efficiency) as opp_attack_efficiency
    from vbdata.team_season_stats
    where season_id = (select season_id from ${selected})
),
own as (
    select attack_efficiency, serve_efficiency, positive_reception_pct, attack_kill_pct,
        opp_attack_efficiency
    from vbdata.team_season_stats
    where season_id = (select season_id from ${selected}) and team_id = '${params.team}'
)
select 'Attack efficiency' as metric, 'This team' as who, attack_efficiency as value from own
union all select 'Attack efficiency', 'League average', attack_efficiency from league
union all select 'Kill %', 'This team', attack_kill_pct from own
union all select 'Kill %', 'League average', attack_kill_pct from league
union all select 'Serve efficiency', 'This team', serve_efficiency from own
union all select 'Serve efficiency', 'League average', serve_efficiency from league
union all select 'Positive reception %', 'This team', positive_reception_pct from own
union all select 'Positive reception %', 'League average', positive_reception_pct from league
union all select 'Opponents'' attack eff.', 'This team', opp_attack_efficiency from own
union all select 'Opponents'' attack eff.', 'League average', opp_attack_efficiency from league
```

<BarChart data={versus} x=metric y=value series=who type=grouped yFmt=pct0 swapXY=true emptySet=pass emptyMessage="No data for this selection" />

## Matches

```sql matches
select match_date, opponent_name, opponent_link, case when is_home then 'home' else 'away' end as venue,
    team_score, set_scores, case when is_win then 'W' else 'L' end as result
from vbdata.team_form
where team_id = '${params.team}' and season_id = (select season_id from ${selected})
order by match_date desc
```

<DataTable data={matches} link=opponent_link rows=15 emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="d mmm yyyy" />
    <Column id=result title="" />
    <Column id=team_score title="Score" align=center />
    <Column id=opponent_name title="Opponent" />
    <Column id=venue title="" />
    <Column id=set_scores title="Sets" />
</DataTable>

## Players

```sql players
select full_name, position, matches_played, sets_played, points_total, points_per_set,
    attack_efficiency, service_aces, block_points, positive_reception_pct, player_link
from vbdata.player_season_stats
where team_id = '${params.team}' and season_id = (select season_id from ${selected})
order by points_total desc
```

<DataTable data={players} link=player_link rows=all emptySet=pass emptyMessage="No data for this selection">
    <Column id=full_name title="Player" />
    <Column id=position title="Pos" />
    <Column id=matches_played title="M" />
    <Column id=sets_played title="Sets" />
    <Column id=points_total title="Points" contentType=colorscale />
    <Column id=points_per_set title="Pts/set" fmt=num2 />
    <Column id=attack_efficiency title="Attack eff." fmt=pct1 />
    <Column id=service_aces title="Aces" />
    <Column id=block_points title="Blocks" />
    <Column id=positive_reception_pct title="Pos. rec. %" fmt=pct0 />
</DataTable>

```sql upcoming
select match_date, start_time, kickoff_local,
    case when team_a_id = '${params.team}' then team_b_name else team_a_name end as opponent
from vbdata.fixtures
where not is_placeholder
    and season_id = (select season_id from ${selected})
    and '${params.team}' in (team_a_id, team_b_id)
order by match_date
limit 5
```

{#if upcoming.length > 0}

## Next matches

<DataTable data={upcoming} emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="ddd d mmm yyyy" />
    <Column id=kickoff_local title="Time" />
    <Column id=opponent title="Opponent" />
</DataTable>

{/if}
