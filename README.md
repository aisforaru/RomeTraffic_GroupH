# Road accidents in Lazio

*When and where are road accidents in Lazio most dangerous?*
1.⁠ ⁠Which hours and days have the most accidents in Rome?
2.⁠ ⁠Are accidents more serious in the rain, at night, or on certain road types?
3.⁠ ⁠Is Rome more dangerous than the rest of Lazio?

## Team

Aruzhan Rakhmzhan, Sofia De Santis, Chiara Rossi, Eldar Kurbanov, Artem Shelygin

## How to run

**Requirements:** Docker Desktop (running) and Git. Nothing else is needed: Python, PostgreSQL and all the libraries run inside containers.

```bash
git clone https://github.com/aisforaru/RomeTraffic_GroupH.git
cd RomeTraffic_GroupH
cp .env.example .env            # Windows PowerShell: Copy-Item .env.example .env
docker compose up --build -d
```

Then open **http://localhost:8501** in the browser.

What happens after `docker compose up`:

1. **db** starts PostgreSQL and, on the first start, creates the tables (`schema.sql`, `lookups.sql`).
2. **loader** waits until the database is healthy, downloads the ISTAT files 2020–2024 (~38 MB, saved in `./data`), loads 775,951 accidents into the database and then stops. `Exited (0)` is normal: it means it finished without errors.
3. **app** starts after the loader and serves the Streamlit dashboard on port 8501.

The first run takes about 2 minutes (building the images and downloading the data). Later runs take about 30 seconds.

### Useful commands

| Command                           | What it does                                                                                                                        |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `docker compose ps -a`          | Shows all containers and their status (db should be `healthy`, loader `Exited (0)`, app `Up`)                                 |
| `docker compose logs -f loader` | Shows the loader messages and the load times (press Ctrl+C to stop watching)                                                        |
| `docker compose down`           | Stops everything; the data stays in the database volume                                                                             |
| `docker compose down -v`        | Stops everything and **deletes the database**. Use it for a fresh start: the tables are created only when the database is new |

If port 5432 or 8501 is already used on your laptop (for example by a local PostgreSQL), stop that program or change the left number in `ports:` in `docker-compose.yml`.

## Data
**Source:** ISTAT – *Rilevazione degli incidenti stradali con lesioni a persone: microdati ad uso pubblico*, years **2020–2024** (ISTAT publishes 2010–2024).
https://www.istat.it/microdati/rilevazione-degli-incidenti-stradali-con-lesioni-a-persone-3/

**Licence:** [Creative Commons Attribution 4.0 (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). This is the default licence for all ISTAT website content ([Note legali](https://www.istat.it/note-legali/)). Public-use files are free to download without registration.

- One row per road accident with injuries in **all of Italy**: **775,951 accidents** over 5 years.
- One zip per year, **~38 MB in total**. They are free to download without logging in, so the loader fetches them by itself (`loader/load_data.py`) and keeps them in `./data/raw`. The data is not in the repository (`data/` is in `.gitignore`).
- We load the whole of Italy into the database. Lazio (provinces 056–060) and Rome city (province 058, municipality 091) are selected later, in the SQL queries. This keeps the loader simple and leaves room for other regions.

**Cleaning done by the loader:**
1. Read the tab-separated `.txt` inside each zip (`latin-1`), with all values as text first.
2. Keep the **16 columns** we agreed on and give them English names (`ora` → `hour`, `condizioni_meteorologiche` → `weather`, `morti_entro_30_giorni` → `deaths_30d`, …).
3. Fix the types: province and municipality codes stay text with their leading zeros (`58` → `058`); all other codes and counts become integers; the year is stored as `2024`, not `24`.
4. Hour code `25` means "unknown" in ISTAT, so it becomes `NULL`.
5. Add `accident_id = year × 1,000,000 + row number`, unique across the years.

**Data sizes for the measurements:** `--fraction 0.25 / 0.5 / 1.0` takes a sample stratified by year (each year keeps the same share) and nested (the 25% sample is inside the 50% one), with a fixed seed, so every run loads the same rows. `--dev` loads 25% of Rome city only, for quick tests.

## Architecture

![Architecture](docs/architecture.png)

`docker compose up` starts three containers on one Docker network. They reach each other by service name (`db`), not `localhost`.

| Container | What it does | Talks to |
|---|---|---|
| **loader** (Python, `loader/`) | Downloads the ISTAT zips, cleans the data, takes the sample, sends all rows to PostgreSQL with one `COPY`, then exits | ISTAT website (HTTPS), `db` |
| **db** (PostgreSQL 16) | Stores the `accidents` table, 3 lookup tables and the indexes; creates the tables from `SQL/sql/` on the first start | — |
| **app** (Streamlit, `app/`) | Runs the SQL queries for Q1–Q3 and shows the charts | `db`, browser on `localhost:8501` |

- **Start order:** `db` → `loader` (after the `pg_isready` healthcheck passes) → `app` (after the loader exits with code 0). So the dashboard never opens on an empty database.
- **Data passes through the database:** the loader writes rows and the app reads them. No files are shared between containers.
- **Storage:** the database lives in the named volume `dbdata`, so it survives `docker compose down`. The downloaded zips stay in `./data/raw` on the laptop, so later runs do not download them again.
- **Why `COPY`:** it sends all 775,951 rows in one stream instead of one `INSERT` per row. Loading 100% of the data into the database takes about 2 s without indexes and about 6 s with the 4 indexes in `schema.sql`, which PostgreSQL updates for every row (see Measurements).

## Database

PostgreSQL 16 (`SQL/sql/schema.sql`, `SQL/sql/lookups.sql`). Every accident has the same fixed columns, and most values are numeric codes, so we use a star-like schema with one central fact table plus three small lookup tables linked via SQL joins:

- **`accidents`** (775,951 rows, 17 columns): stores one row per accident (`accident_id` primary key, `year`, `province_code`, `municipality_code`, `weekday`, `quarter`, `hour`, road/weather codes, `deaths_24h`, `deaths_30d`, `injured`).
- **`weather_lookup`**, **`road_surface_lookup`**, **`province_lookup`**: decode numeric ISTAT codes into human-readable labels.

To speed up dashboard filters and joins, four B-tree indexes are created on `accidents`:

- `idx_accidents_geo_year (province_code, municipality_code, year)` — speeds up area and year filters (`WHERE` clauses across Q1–Q3).
- `idx_accidents_year (year)` — speeds up year-only filtering.
- `idx_accidents_weather (weather)` and `idx_accidents_road_surface (road_surface)` — speed up joins and groupings in Q2.

## Processing

Filter Lazio, translate codes, compute accidents by hour and day, severity
(deaths + injured per accident) by weather, night/day and road type,
and compare Rome with the rest of Lazio.

## What the user sees

A Streamlit dashboard with charts for the three questions.

## Results

### Q1 · Which hours and days have the most accidents in Rome?

Rome city (ISTAT codes 058/091), 2024: **13,924 accidents with injuries**,
**134 deaths** within 30 days and **17,196 injured**.

| Finding             | Value                                                                                |
| ------------------- | ------------------------------------------------------------------------------------ |
| Busiest hour        | **08:00**, 917 accidents                                                       |
| Second peak         | **18:00**, 909 accidents                                                       |
| Quietest hours      | **03:00–04:00**, 112 and 127 accidents                                        |
| Busiest day         | **Friday**, 2,233 accidents                                                    |
| Quietest day        | **Sunday**, 1,421 accidents                                                    |
| Weekend vs weekday  | Saturdays and Sundays have **28% fewer** accidents per day than Monday–Friday |
| Busiest single slot | **Tuesday 08:00**, 192 accidents                                               |

- On weekdays, accidents form two peaks: around **08:00** and **17:00–18:00**.
- On weekends there is no clear morning peak. The accidents are spread more evenly over late morning and afternoon.
- Between midnight and 05:00 there are far fewer accidents than during the day.

**Limits of the data:** ISTAT rounds the hour, and 578 accidents (4%) have no
recorded hour, so they are left out of the hour charts. The data gives the
weekday and the quarter, but not the exact date, so holidays or specific days
cannot be analysed.

### Q2 · Are accidents more serious in the rain, at night, or on certain road types?

Using official ISTAT severity indices (`Mortality Index = deaths / accidents × 100`, `Injury Index = injured / accidents × 100`) for Rome city (`058/091`):

| Factor | 2024 | All years (2020–2024) |
| --- | --- | --- |
| **Night (`20:00–05:59`)** | **0.98%** mortality (2,768 accidents) | **1.30%** mortality (12,340 accidents) |
| **Day (`06:00–19:59`)** | **0.54%** mortality (10,578 accidents) | **0.80%** mortality (44,968 accidents) |
| **Highest-mortality weather** | **Other / Unknown** (~2.7%), followed by **Clear** (~1.0%) | **Fog** (~2.5%), followed by **Other / Unknown** (~1.2%) |
| **Rain vs. Clear** | **Rain** (~0.6%) is lower than **Clear** (~1.0%) | **Rain** (~1.0%) is slightly lower than **Clear** (~1.1%) |
| **Highest-mortality surface** | **Dry** (~1.0%), followed by **Wet** (~0.6%) | **Icy** (~4.8%), followed by **Dry** (~1.1%) and **Wet** (~1.0%) |

- **Night vs. day:** Across 2020–2024, nighttime accidents account for only **21.5%** of accidents with a known hour (12,340 vs. 44,968), yet their mortality index is **1.6× higher** than during the day (**1.30%** vs. **0.80%**). In 2024, night mortality (**0.98%**) is nearly double day mortality (**0.54%**). (Only 2023 showed similar daytime and nighttime rates: **1.21%** vs. **1.16%**.)
- **Weather and road surface:** Rain and wet roads do not show higher mortality rates than clear/dry conditions in Rome city. Rare low-visibility or low-traction conditions (**Fog** and **Icy** surfaces across 2020–2024) display the highest mortality indices, though they represent a small fraction of total accidents (categories with $\le 30$ accidents for weather or $\le 20$ for surface are filtered out to reduce small-sample noise).
- **2020 lockdown effect:** During 2020, total accidents dropped sharply (1,518 at night and 6,479 by day), while nighttime mortality peaked at **1.78%**.

### Q3 · Is Rome more dangerous than the rest of Lazio?

Comparing **Rome City** (`058/091`), the **Rome Province belt** (`058`, excluding `091`), and the outer Lazio provinces (**Latina, Frosinone, Viterbo, Rieti**):

| Territory / Metric | 2024 | All years (2020–2024) |
| --- | --- | --- |
| **Rome City accidents** | **13,924** | **59,280** |
| **Rome City mortality index** | **0.96%** | **1.12%** |
| **Rest of Lazio mortality index** | **2.53%** (**+1.57 pp** vs. Rome City) | **2.70%** (**+1.58 pp** vs. Rome City) |
| **Highest-mortality province** | **Rieti** (~4.4%) | **Rieti** (~4.3%) |

- **Volume vs. lethality:** Rome City concentrates roughly **two-thirds (~66%)** of all road accidents in Lazio (**13,924** in 2024; **59,280** across 2020–2024), but records the **lowest mortality index** in the region (**0.96%** in 2024; **1.12%** overall).
- **Rest of Lazio:** Peripheral provinces (led by **Rieti**, followed by **Latina**, **Frosinone**, and **Viterbo**) experience far fewer total accidents than Rome City, yet their combined mortality index is more than **2.4× higher** (**2.70%** vs. **1.12%** across 2020–2024), a pattern that holds consistently in every single year from 2020 to 2024.

## Measurements

Load time, query time (with and without indexes), peak memory (docker stats)
and database size on disk, with 25%, 50% and 100% of the data.

### First results (checkpoint, 12 Nov)

Full pipeline started with `docker compose up --build`, with 100% of the data (ISTAT 2020–2024, 775,951 accidents).
Laptop: Windows, AMD Ryzen AI 7 350, 16 GB RAM.

| Date   | Run                                | Read + clean | Copy into db | Total loader time |
| ------ | ---------------------------------- | ------------ | ------------ | ----------------- |
| 7 Nov  | First run (ISTAT files downloaded) | 21.86 s      | 2.81 s       | 24.68 s           |
| 10 Nov | ISTAT files already in `./data`  | 13.64 s      | 3.68 s       | 17.36 s           |

What we see so far:

- Copying 775,951 rows into PostgreSQL with `COPY` takes less than 4 seconds: most of the time goes into reading and cleaning the five files.
- Downloading the ISTAT files adds about 7 seconds, so later runs are faster.
- From `docker compose up` (images already built): the database is ready after about 9 s, the loader finishes after about 27 s, then the dashboard starts. Building the images the first time takes about 64 s.

### Scalability: 25%, 50% and 100% of the data, without indexes (14 Nov)

Script: `measure/benchmark.py` (run it with `python measure/benchmark.py`). It runs the loader 3 times for each fraction and reads the peak memory of the containers with `docker stats` every second. Raw results: `measure/results_no_indexes.csv`. Same laptop as above, with the dashboard off and other programs closed.

| Data | Rows    | Read + clean | Copy into db | Total loader time   | Peak RAM loader | Peak RAM db |
| ---- | ------- | ------------ | ------------ | ------------------- | --------------- | ----------- |
| 25%  | 193,986 | 7.70 s       | 0.61 s       | 8.33 s (7.91–8.68) | 408 MiB         | 60 MiB      |
| 50%  | 387,974 | 7.03 s       | 1.08 s       | 8.13 s (8.05–8.25) | 371 MiB         | 104 MiB     |
| 100% | 775,951 | 6.95 s       | 2.07 s       | 9.03 s (8.81–9.20) | 395 MiB         | 144 MiB     |

Times are the mean of 3 runs; min–max of the total in brackets.

What we see:

- **Copy into the database scales linearly:** doubling the rows roughly doubles the time (0.61 → 1.08 → 2.07 s), about 375,000 rows per second.
- **Read + clean stays around 7 s** for every fraction, because the loader always reads all five ISTAT files and samples afterwards. This is the bottleneck: with 100% of the data it is 77% of the total time.
- So **the total grows only from 8.3 s to 9.0 s** while the data becomes four times bigger.
- **Loader memory stays around 400 MiB** for the same reason: all rows are in memory before sampling. **Database memory grows with the data:** 60 → 104 → 144 MiB.
- The 3 runs differ by less than 0.8 s, so the results are stable. They are faster than the 10 Nov run (17.36 s) because the dashboard was off and fewer programs were open.
- With much more data, the first thing to change would be the loader: reading the files in chunks would keep its memory low, while `COPY` already scales well.

### Loading with indexes (16 Nov)

Since 16 Nov the four indexes are created in `schema.sql`, before the data is loaded. We ran the same benchmark again on a fresh database (`docker compose down -v`). Raw results: `measure/results_with_indexes.csv`.

| Data | Rows    | Read + clean | Copy into db | Total loader time      | Peak RAM loader | Peak RAM db |
| ---- | ------- | ------------ | ------------ | ---------------------- | --------------- | ----------- |
| 25%  | 193,986 | 8.11 s       | 1.30 s       | 9.43 s (9.06–9.95)    | 476 MiB         | 94 MiB      |
| 50%  | 387,974 | 7.86 s       | 2.51 s       | 10.40 s (9.67–10.76)  | 412 MiB         | 148 MiB     |
| 100% | 775,951 | 7.81 s       | 6.10 s       | 13.93 s (13.02–14.75) | 481 MiB         | 215 MiB     |

Copy into the database, without vs with indexes:

| Data | Without indexes | With indexes | Slower by |
| ---- | --------------- | ------------ | --------- |
| 25%  | 0.61 s          | 1.30 s       | 2.1×     |
| 50%  | 1.08 s          | 2.51 s       | 2.3×     |
| 100% | 2.07 s          | 6.10 s       | 2.9×     |

What we see:

- **Indexes make queries much faster but loading slower:** with 100% of the data, copying takes 6.10 s instead of 2.07 s, because PostgreSQL updates the four indexes for every row it inserts. The total loader time goes from 9.03 s to 13.93 s.
- **With indexes, copy no longer scales linearly:** from 50% to 100% the copy time grows 2.4×, because the indexes get bigger and each insert costs a bit more.
- **Database memory is higher** (215 MiB instead of 144 MiB with 100% of the data), because the indexes are also kept in memory.
- Read + clean takes about 8 s here vs about 7 s on 14 Nov: same work, small differences between days on the same laptop.
- **Trade-off:** our data is loaded once and queried many times, so the indexes are worth it: about 5 s more at startup, and dashboard queries up to 19× faster. With much more data, the usual fix is to load the data first and create the indexes afterwards, which is faster than updating them row by row.

### Dashboard memory (3 Dec)

With the dashboard open (100% of the data, with indexes), while switching area, year and tabs, `docker stats` showed these peaks. Same laptop as above.

| Container | Peak RAM |
|---|---|
| app (Streamlit) | ~118 MiB |
| db (PostgreSQL) | ~154 MiB |

The dashboard uses little memory, and almost the same at rest and while working: the queries run inside PostgreSQL, and the app only keeps the small result tables for the charts (cached for 10 minutes).

### Query times (with and without indexes) and disk size

Measured on 100% of the data (775,951 rows) in PostgreSQL 16 (GitHub Codespaces). Query times are the mean of 3 runs (`\timing on` in `psql`).

| Query                      | Filter / Operation  | Without indexes | With indexes | Speedup |
| -------------------------- | ------------------- | --------------- | ------------ | ------- |
| Q1 (`Q1_HOUR_X_WEEKDAY`) | Rome city + 2024    | 84.0 ms         | 4.5 ms       | ~19×   |
| Q2 (`Q2_BY_WEATHER`)     | Lazio + 2024 + join | 80.6 ms         | 51.1 ms      | ~1.6×  |
| Q3 (`Q3_GEOGRAPHIC`)     | Lazio (all years)   | 162.8 ms        | 15.8 ms      | ~10×   |

**Disk size (original ISTAT files vs PostgreSQL):**

- Original ISTAT `.zip` files (`data/raw`): **~38 MB**
- PostgreSQL database without custom indexes: **75 MB** (`accidents` table: 68 MB)
- PostgreSQL database with 4 custom indexes: **114 MB** (`accidents` table + indexes: 107 MB; indexes take 39 MB)

What we see:

- **Composite index on `(province_code, municipality_code, year)` cuts Q1 latency by ~19×** (84.0 → 4.5 ms) and Q3 by ~10× (162.8 → 15.8 ms), avoiding full sequential scans on 775,951 rows.
- **Q2 improves more moderately** (80.6 → 51.1 ms) because filtering across all 5 Lazio provinces in 2024 still aggregates a larger slice of rows and joins `weather_lookup`.
- **Disk overhead is small:** the 4 B-tree indexes add 39 MB (bringing the total database to 114 MB vs ~38 MB of compressed ISTAT `.zip` archives), keeping all dashboard queries well under 55 ms.

## Who did what
- **Aruzhan Rakhmzhan:** Repository setup, data loader (`loader/`: download of the ISTAT files, cleaning, stratified 25/50/100% sampling, loading with `COPY`), README Data and Architecture sections, architecture diagram (`docs/architecture.png`), slides coordination.
- **Sofia De Santis:** Database schema (`schema.sql`), lookup tables (`lookups.sql`), query indexing, and query latency & disk-size benchmarks.
- **Chiara Rossi:** Docker Compose setup (`docker-compose.yml`, `.env.example`, healthcheck and startup order), How to run section, benchmark script (`measure/benchmark.py`) and load-time, memory and scalability measurements (25/50/100%, with and without indexes), fix of the Q3 crash and chart values (Decimal), reviews and merges of teammates' PRs.
- **Eldar Kurbanov:** Streamlit dashboard (`app/dashboard.py`: layout, area/year filters, tabs, Q1 charts and heatmap, query timings), app container (`app/Dockerfile`, `app` service in `docker-compose.yml`), Q1 queries (`app/queries.py`), fix of the Q1 death count (24 h + 30 days), README Q1 results, live demo and backup video.
- **Artem Shelygin:** Q2 severity and Q3 geographic SQL queries (`Q2_*`, `Q3_*` in `app/queries.py`), Tabs 2 and 3 dashboard visualizations and metrics (`app/dashboard.py`).
