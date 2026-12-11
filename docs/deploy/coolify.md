# Deploy on Coolify (small VPS)

Production runs `docker-compose.prod.yml` at **https://vbdata.kamilstankowski.pl**:

```text
Coolify proxy (HTTPS) ─► gateway (nginx, one login) ─┬─ /          dashboards (static site)
                                                     └─ /dagster/  Dagster UI
dagster-daemon: schedules, automation and runs (crawl → load → dbt → checks → read copy → site)
postgres: Dagster run history · volumes: vbdata-data, vbdata-site, dagster-storage, dagster-db
```

The league data may not be republished (see `docs/sources/plusliga.md`), so
everything sits behind a login. Only `/healthz` is public.

## 0. Swap on the VPS (once)

The nightly dashboard build (Evidence/Vite) needs about 4 GB in total for a
few minutes (measured on a 4 GB, 2 vCPU VPS). The daemon container has a hard
**2 GB RAM** cap, so your other apps keep their memory, and it may overflow into
up to 4 GB of **swap** (`memswap_limit: 6g`). Without enough swap the build is
killed (`Killed` in the Dagster failure). Check with `free -h`, and create a
**4 GB** swap file as root:

```bash
fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
```

```bash
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

Keep the default `vm.swappiness=60`. With a low value (e.g. 10), the kernel
kills the build at the container's RAM cap instead of swapping.

## 1. DNS

Add an **A record** `vbdata.kamilstankowski.pl` → the VPS IP (the same IP as
`kamilstankowski.pl`). Skip this if you have a wildcard record.

## 2. Create the resource in Coolify

1. *Projects* → your project → *+ New* → **Docker Compose** (from a public
   Git repository): `https://github.com/m2gnvm/vb_data_io`, branch `main`.
2. **Docker Compose location:** `/docker-compose.prod.yml`.
3. In the service list, open **gateway** → *Domains*:
   `https://vbdata.kamilstankowski.pl`. The container port is 80. Leave the
   other services without a domain.
4. *Environment variables* (Coolify lists them from the compose file):

   | Variable | Value |
   |---|---|
   | `VBDATA_AUTH_USER` | login for the site, e.g. `kamil` |
   | `VBDATA_AUTH_PASSWORD` | a long random password |
   | `POSTGRES_PASSWORD` | another long random password |
   | `VBDATA_PUBLIC_URL` | `https://vbdata.kamilstankowski.pl` (optional, the default) |
   | `VBDATA_ALERT_WEBHOOK_URL` | optional Slack/Discord-compatible webhook |

5. **Deploy.** The first build takes 5–10 minutes (Python and Node dependencies).

## 3. Seed the data (recommended)

A fresh server builds everything from Bronze. Instead of re-crawling five
seasons of three leagues (≈ 2.5 hours of polite crawling), upload your local
raw HTML. It is path-independent, and the server builds its own lakehouse from
it. On your laptop:

```bash
tar -czf bronze.tar.gz -C data bronze
```

```bash
scp bronze.tar.gz root@<vps-ip>:/tmp/
```

On the VPS (the volume name is shown in Coolify, or with `docker volume ls | grep vbdata-data`):

```bash
docker run --rm -v <prefix>_vbdata-data:/data -v /tmp:/in alpine tar -xzf /in/bronze.tar.gz -C /data
```

Then, in Dagster (`/dagster/`): *Assets* → select `bronze/plusliga_*`,
`bronze/tauron1liga_*` and `bronze/tauronligakobiet_*` (the 8 tables of each
league) → **Materialize**. Automation builds dbt, the checks, the read copy and
the dashboards. The first full build takes about 20–30 minutes on a small VPS.

Without seeding, open *Assets* → `bronze/<league>_pages` → **Materialize** →
pick partitions (seasons). The crawls run one after another.

## Running

- Crawl schedules start **on** in production (`VBDATA_SCHEDULES=running`):
  every night at 05:00 Warsaw, September to May, then the catch-up job at 06:00.
- Small-server settings in the compose file: one run at a time
  (`dagster.prod.yaml`) and one step at a time
  (`VBDATA_MAX_CONCURRENT_STEPS=1`), RAM limits per container (about 3 GB in
  total at worst, usually ~1.2 GB), 2 dbt threads and a 700 MB DuckDB limit.
- **Dashboards are rebuilt once a night** by the 06:00 catch-up job
  (`VBDATA_DASHBOARDS_SCHEDULE=nightly`), because the build is the heavy part.
  Crawls and dbt still update the data, the checks and the read copy as soon
  as new pages arrive. To rebuild now: Dagster → `serving/dashboards` →
  *Materialize*.
- Updating: push to `main`, then *Redeploy* in Coolify (or enable auto-deploy
  on push). Data stays in the volumes.
- Logs: Coolify → the resource → *Logs*, or Dagster → *Runs*.
- Backups: the `vbdata-data` volume holds Bronze (irreplaceable history) and
  the lakehouse. Silver, Gold and the site can be rebuilt from Bronze.
