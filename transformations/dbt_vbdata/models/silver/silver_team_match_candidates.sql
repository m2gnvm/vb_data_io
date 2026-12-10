-- Review list for cross-league team merges (ADR-010): pairs of teams from
-- different sources of the same gender whose names share a distinctive word
-- (usually the city). Women's and men's clubs are never candidates.
-- Sponsor names change every season, so teams are merged by a reviewed row in
-- the id_overrides seed, never automatically. already_merged shows the state.
with names as (
    select distinct source_name, team_id as source_team_id, team_name
    from {{ ref('brz_pls__team_seasons') }}
    where _is_latest
),

tokens as (
    select distinct n.source_name, n.source_team_id, n.team_name, t.token, s.gender
    from names as n
    join {{ ref('sources') }} as s using (source_name),
        unnest(string_split({{ slug('n.team_name') }}, '-')) as t(token)
    where length(t.token) >= 4
),

distinctive as (
    -- words used by few clubs (a city), not by many (a sponsor or "volley")
    select token
    from tokens
    group by token
    having count(distinct source_name || ':' || source_team_id) <= 3
),

pairs as (
    select
        a.source_name as source_a, a.source_team_id as team_id_a,
        b.source_name as source_b, b.source_team_id as team_id_b,
        list(distinct a.token order by a.token) as shared_words
    from tokens as a
    join tokens as b
        on a.token = b.token and a.source_name < b.source_name and a.gender = b.gender
    join distinctive as d on d.token = a.token
    group by all
)

select
    p.source_a,
    p.team_id_a,
    (select max(team_name) from names as n
        where n.source_name = p.source_a and n.source_team_id = p.team_id_a) as team_name_a,
    p.source_b,
    p.team_id_b,
    (select max(team_name) from names as n
        where n.source_name = p.source_b and n.source_team_id = p.team_id_b) as team_name_b,
    p.shared_words,
    {{ canonical_id('team', 'p.team_id_a', 'p.source_a') }}
        = {{ canonical_id('team', 'p.team_id_b', 'p.source_b') }} as already_merged
from pairs as p
order by already_merged, p.source_a, team_name_a
