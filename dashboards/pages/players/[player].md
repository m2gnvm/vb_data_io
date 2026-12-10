---
title: Player
---

```sql player
select * from vbdata.players where player_id = '${params.player}'
```

# {player[0].full_name}

{player[0].position} · <Value data={player} column=height_cm /> cm · born <Value data={player} column=birth_date fmt="d mmm yyyy" />

## Seasons

```sql seasons
select
    s.season_name,
    p.season_id,
    p.team_name,
    p.team_link,
    p.matches_played,
    p.sets_played,
    p.points_total,
    p.points_per_set,
    p.attack_efficiency,
    p.service_aces,
    p.block_points,
    p.positive_reception_pct
from vbdata.player_season_stats as p
join vbdata.seasons as s using (season_id)
where p.player_id = '${params.player}'
order by s.start_year desc
```

<DataTable data={seasons} link=team_link emptySet=pass emptyMessage="No data for this selection">
    <Column id=season_name title="Season" />
    <Column id=team_name title="Team" />
    <Column id=matches_played title="M" />
    <Column id=sets_played title="Sets" />
    <Column id=points_total title="Points" />
    <Column id=points_per_set title="Pts/set" fmt=num2 />
    <Column id=attack_efficiency title="Attack eff." fmt=pct1 />
    <Column id=service_aces title="Aces" />
    <Column id=block_points title="Blocks" />
    <Column id=positive_reception_pct title="Pos. rec. %" fmt=pct0 />
</DataTable>

## Match by match

```sql season_options
select distinct p.season_id, s.season_name, s.start_year
from vbdata.player_match_stats as p
join vbdata.seasons as s using (season_id)
where p.player_id = '${params.player}'
order by s.start_year desc
```

<Dropdown data={season_options} name=season value=season_id label=season_name title="Season" />

```sql matches
select
    match_date,
    opponent_name,
    sets_played,
    points_total,
    attack_kills,
    attack_attempts,
    attack_efficiency,
    service_aces,
    block_points,
    positive_reception_pct
from vbdata.player_match_stats
where player_id = '${params.player}' and season_id = '${inputs.season.value}'
order by match_date
```

<LineChart data={matches} x=match_date y=points_total title="Points per match" markers=true emptySet=pass emptyMessage="No data for this selection" />

<DataTable data={matches} rows=all emptySet=pass emptyMessage="No data for this selection">
    <Column id=match_date title="Date" fmt="d mmm yyyy" />
    <Column id=opponent_name title="Opponent" />
    <Column id=sets_played title="Sets" />
    <Column id=points_total title="Points" contentType=colorscale />
    <Column id=attack_kills title="Kills" />
    <Column id=attack_attempts title="Attacks" />
    <Column id=attack_efficiency title="Attack eff." fmt=pct0 />
    <Column id=service_aces title="Aces" />
    <Column id=block_points title="Blocks" />
    <Column id=positive_reception_pct title="Pos. rec. %" fmt=pct0 />
</DataTable>
