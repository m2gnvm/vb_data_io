---
title: Players
---

Season leaderboards. Efficiency rankings only include players with enough attempts. Looking for someone? See the [player directory](/players/directory).

```sql seasons
select season_id, season_name from vbdata.seasons order by start_year desc
```

<Dropdown data={seasons} name=season value=season_id label=season_name title="Season" />

<Dropdown name=position title="Position">
    <DropdownOption value="%" valueLabel="All positions" />
    <DropdownOption value="OH" valueLabel="Outside hitter" />
    <DropdownOption value="OPP" valueLabel="Opposite" />
    <DropdownOption value="MB" valueLabel="Middle blocker" />
    <DropdownOption value="S" valueLabel="Setter" />
    <DropdownOption value="L" valueLabel="Libero" />
</Dropdown>

```sql stats
select
    full_name || ' (' || team_name || ')' as player,
    *
from vbdata.player_season_stats
where season_id = '${inputs.season.value}'
    and position like '${inputs.position.value}'
```

```sql top_points
select player, points_total from ${stats} order by points_total desc limit 10
```

```sql top_aces
select player, service_aces from ${stats} order by service_aces desc limit 10
```

```sql top_blocks
select player, block_points from ${stats} order by block_points desc limit 10
```

```sql top_attack
select player, attack_efficiency, attack_attempts
from ${stats}
where attack_attempts >= 100
order by attack_efficiency desc
limit 10
```

```sql top_reception
select player, positive_reception_pct, reception_attempts
from ${stats}
where reception_attempts >= 100
order by positive_reception_pct desc
limit 10
```

<Grid cols=2>
    <BarChart data={top_points} x=player y=points_total swapXY=true title="Points" sort=false emptySet=pass emptyMessage="No data for this selection" />
    <BarChart data={top_aces} x=player y=service_aces swapXY=true title="Aces" sort=false emptySet=pass emptyMessage="No data for this selection" />
    <BarChart data={top_blocks} x=player y=block_points swapXY=true title="Block points" sort=false emptySet=pass emptyMessage="No data for this selection" />
    <BarChart data={top_attack} x=player y=attack_efficiency swapXY=true title="Attack efficiency (≥ 100 attempts)" yFmt=pct0 sort=false emptySet=pass emptyMessage="No data for this selection" />
    <BarChart data={top_reception} x=player y=positive_reception_pct swapXY=true title="Positive reception % (≥ 100 attempts)" yFmt=pct0 sort=false emptySet=pass emptyMessage="No data for this selection" />
</Grid>

## All players

<DataTable data={stats} link=player_link rows=25 search=true emptySet=pass emptyMessage="No data for this selection">
    <Column id=full_name title="Player" />
    <Column id=team_name title="Team" />
    <Column id=position title="Pos" />
    <Column id=matches_played title="M" />
    <Column id=sets_played title="Sets" />
    <Column id=points_total title="Points" contentType=colorscale />
    <Column id=points_per_set title="Pts/set" fmt=num2 />
    <Column id=attack_efficiency title="Attack eff." fmt=pct1 />
    <Column id=service_aces title="Aces" />
    <Column id=serve_efficiency title="Serve eff." fmt=pct1 />
    <Column id=block_points title="Blocks" />
    <Column id=positive_reception_pct title="Pos. rec. %" fmt=pct0 />
</DataTable>
