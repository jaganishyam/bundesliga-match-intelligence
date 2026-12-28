# Bundesliga Match Intelligence

Elo ratings, season simulations and an honest look at home advantage, built on 16 seasons (2010/11 to 2025/26) of the 1. and 2. Bundesliga from the free [OpenLigaDB](https://www.openligadb.de/) API.

![Replay of a real comeback on the home page](docs/images/replay.png)

## What it does

- Collects every match and goal, keeps the raw JSON and loads it into PostgreSQL.
- Rebuilds each league table from the match results and compares it with the official one.
- Rates every club with an Elo model that is fitted on 2010/11 to 2018/19 and tested only on later seasons.
- Plays the rest of the season 10,000 times after every matchday to get the chances for the title, the top 4 and the bottom 3.
- Shows everything in a Streamlit app that reads from SQL only.

## Results

On the test seasons, lower is better:

<!-- results:start -->
| | Elo model | Historical averages |
|---|---|---|
| Brier score, both leagues | **0.617** | 0.651 |
| Bundesliga | **0.598** | 0.650 |
| 2. Bundesliga | **0.636** | 0.652 |

- 9,180 matches, 30 of 30 league-seasons complete.
- In the Bundesliga the home win rate fell from 45.1 % with fans to 40.1 % without (-5.0 points, small enough to be chance). In the 2. Bundesliga the home win rate rose from 42.6 % with fans to 44.7 % without (+2.1 points, small enough to be chance).
- FC Bayern München had the longest unbeaten run: 53 matches.

_Preview data. The results come from openfootball on GitHub, which mirrors OpenLigaDB from 2020/21 on. Missing here: 2. Bundesliga 2010/11 and 2011/12, goal scorers before 2020/21, attendance, stadiums and the official tables. Run the pipeline once to replace it with the full OpenLigaDB data._
<!-- results:end -->

The full write-up, including where the model fails, is in [docs/report.md](docs/report.md).

![Title chances after every matchday](docs/images/title_race.png)

## Getting the data

The repository comes with a small database file, so the app opens right away. To load the full data from OpenLigaDB, use one of these two ways. No API key is needed.

### On GitHub, nothing to install

1. Open the **Actions** tab and choose **Fetch data** on the left.
2. Click **Run workflow**.

GitHub downloads all seasons, runs the tests and the pipeline, and commits the new `data/bundesliga.db`, the report and the results above. If the last step fails with a permission error, go to Settings > Actions > General > Workflow permissions, choose "Read and write permissions" and run it again.

### On your own computer

You need Python 3.10 or newer and PostgreSQL.

```bash
pip install -r requirements.txt
docker compose up -d
```

Without Docker, install PostgreSQL and create the user and the database once:

```sql
CREATE ROLE analyst LOGIN PASSWORD 'change_me';
CREATE DATABASE capstone OWNER analyst;
```

Copy `.env.example` to `.env` (change the password there if you use another one). Then run:

```bash
python -m src.pipeline
```

The first run makes 64 calls with a pause of one second in between and saves every response to `data/raw`. If something fails, run the same command again. It continues with the missing files.

| Command | What it does |
|---|---|
| `python -m src.pipeline` | Full rebuild, downloads only missing raw files |
| `python -m src.pipeline --mode incremental` | Only running seasons and changed matchdays |
| `python -m src.pipeline --offline` | Rebuild from `data/raw` without the API |
| `python -m src.pipeline --refresh` | Download everything again |
| `python -m src.prefect_flow` | The same steps as a Prefect flow |
| `python -m pytest` | Tests. The database tests use their own schema |

To follow the running season, set `LAST_SEASON=2026` in `.env`.

## How it is built

```text
OpenLigaDB ─> data/raw ─> clean tables ─> PostgreSQL ─> validation ─> Elo + backtest ─> simulation ─> quality rules ─> marts ─> app
```

| Folder | Content |
|---|---|
| `src/extract` | API calls with retries, raw files |
| `src/transform` | Flattening, cleaning, schema checks |
| `src/load` | Upserts |
| `src/quality` | Comparison with the official table, 20 quality rules |
| `src/model` | Elo, probabilities, fit, backtest, simulation |
| `sql` | Schema, indexes, the 18 analysis questions, marts |
| `app` | Streamlit app |
| `tests` | pytest |
| `docs` | Report, ER diagram, data dictionary, index proof, demo walkthrough |

Every step is logged in `etl_run_log`, every quality rule in `dq_results`. A failed ERROR rule stops the run before the app's tables are rebuilt.

## Pages of the app

| Page | Question it answers |
|---|---|
| Time machine table | How did the table look after matchday 20? Who was lucky? |
| Title race | When was the title decided? |
| Team profile | How strong was a club over the years? |
| Match predictor | Who wins, and with which score? |
| Home advantage lab | What are the fans worth? |
| Model report card | Can the probabilities be trusted? |
| SQL answers | All 18 questions with query and result |
| Data health | What is missing or wrong in the data? |

## Data source

Match data: [OpenLigaDB](https://www.openligadb.de/), entered by volunteers and published under the ODbL. The database file in the first commit uses results from [openfootball](https://github.com/openfootball/deutschland) (public domain) until the data is fetched.
