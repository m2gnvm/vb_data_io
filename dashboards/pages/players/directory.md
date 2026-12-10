---
title: Player directory
---

Every player in the data, A–Z, with their latest team.

```sql players
select p.full_name, p.position, p.player_link, t.team_name
from vbdata.players as p
left join vbdata.teams as t on t.team_id = p.latest_team_id
order by p.full_name
```

<ul class="columns-1 sm:columns-2 lg:columns-3 text-sm">
{#each players as p}
    <li class="break-inside-avoid"><a href={p.player_link}>{p.full_name}</a> <span class="text-base-content-muted">· {p.position ?? ''} · {p.team_name ?? ''}</span></li>
{/each}
</ul>
