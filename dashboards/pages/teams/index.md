---
title: Teams
---

How the teams compare on attack, serve, block and reception. All numbers are season totals over all phases.

```sql seasons
select season_id, season_name from vbdata.seasons order by start_year desc
```

<Dropdown data={seasons} name=season value=season_id label=season_name title="Season" />

```sql teams
select *
from vbdata.team_season_stats
where season_id = '${inputs.season.value}'
order by wins desc, attack_efficiency desc
```

## Attack vs. defence

Further right means a more efficient attack. Lower means opponents attack less efficiently against this team (block and defence).

<ScatterPlot
    data={teams}
    x=attack_efficiency
    y=opp_attack_efficiency
    series=team_name
    xFmt=pct1
    yFmt=pct1
    xAxisTitle="Attack efficiency (kills − errors − blocked) / attempts"
    yAxisTitle="Opponents' attack efficiency"
    pointSize=14
    echartsOptions={{yAxis: {inverse: true}}} emptySet=pass emptyMessage="No data for this selection" />

## Skills per set

<BarChart data={teams} x=team_name y=aces_per_set swapXY=true title="Aces per set" sort=true emptySet=pass emptyMessage="No data for this selection" />
<BarChart data={teams} x=team_name y=blocks_per_set swapXY=true title="Block points per set" sort=true emptySet=pass emptyMessage="No data for this selection" />
<BarChart data={teams} x=team_name y=positive_reception_pct swapXY=true title="Positive reception %" yFmt=pct0 sort=true emptySet=pass emptyMessage="No data for this selection" />

## All teams

<DataTable data={teams} link=team_link rows=all search=true emptySet=pass emptyMessage="No data for this selection">
    <Column id=team_name title="Team" />
    <Column id=matches_played title="M" />
    <Column id=wins title="W" />
    <Column id=sets_won title="Sets won" />
    <Column id=sets_lost title="Sets lost" />
    <Column id=attack_efficiency title="Attack eff." fmt=pct1 contentType=colorscale />
    <Column id=attack_kill_pct title="Kill %" fmt=pct1 />
    <Column id=serve_efficiency title="Serve eff." fmt=pct1 />
    <Column id=aces_per_set title="Aces/set" fmt=num2 />
    <Column id=blocks_per_set title="Blocks/set" fmt=num2 />
    <Column id=positive_reception_pct title="Pos. rec. %" fmt=pct0 />
    <Column id=opp_attack_efficiency title="Opp. attack eff." fmt=pct1 />
</DataTable>
