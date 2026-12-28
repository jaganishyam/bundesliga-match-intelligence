# Index proof for the rolling form query (Q14)

Median of 7 runs per setup, measured by `src/benchmark.py`.

| Setup | Median time |
|---|---|
| Before: view fact_team_match, sort needed | 26.1 ms |
| Materialized view without index | 19.6 ms |
| After: materialized view with covering index | 11.5 ms |

The index already stores the rows in the order the window function needs (team, kickoff, match) and includes the points, so PostgreSQL can skip the sort step.

Query:

```sql
SELECT team_id, kickoff_utc,
       SUM(points) OVER (PARTITION BY team_id ORDER BY kickoff_utc, match_id
                         ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS points_last_5
FROM fact_team_match
```

## Before: view fact_team_match, sort needed

```text
WindowAgg  (cost=2403.44..2844.08 rows=19584 width=24) (actual time=16.106..24.660 rows=19584 loops=1)
  Buffers: shared hit=224
  ->  Sort  (cost=2403.44..2452.40 rows=19584 width=20) (actual time=16.094..17.138 rows=19584 loops=1)
        Sort Key: "*SELECT* 1".team_id, "*SELECT* 1".kickoff_utc, "*SELECT* 1".match_id
        Sort Method: quicksort  Memory: 1687kB
        Buffers: shared hit=224
        ->  Result  (cost=0.00..1007.36 rows=19584 width=20) (actual time=0.008..8.453 rows=19584 loops=1)
              Buffers: shared hit=224
              ->  Append  (cost=0.00..811.52 rows=19584 width=20) (actual time=0.007..6.656 rows=19584 loops=1)
                    Buffers: shared hit=224
                    ->  Subquery Scan on "*SELECT* 1"  (cost=0.00..356.80 rows=9792 width=20) (actual time=0.007..2.579 rows=9792 loops=1)
                          Buffers: shared hit=112
                          ->  Seq Scan on fact_match  (cost=0.00..258.88 rows=9792 width=71) (actual time=0.007..1.655 rows=9792 loops=1)
                                Filter: (is_finished AND (home_goals_ft IS NOT NULL))
                                Buffers: shared hit=112
                    ->  Subquery Scan on "*SELECT* 2"  (cost=0.00..356.80 rows=9792 width=20) (actual time=0.006..2.525 rows=9792 loops=1)
                          Buffers: shared hit=112
                          ->  Seq Scan on fact_match fact_match_1  (cost=0.00..258.88 rows=9792 width=71) (actual time=0.005..1.607 rows=9792 loops=1)
                                Filter: (is_finished AND (home_goals_ft IS NOT NULL))
                                Buffers: shared hit=112
Planning Time: 0.151 ms
Execution Time: 25.700 ms
```

## Materialized view without index

```text
WindowAgg  (cost=1911.92..2352.56 rows=19584 width=24) (actual time=10.116..18.455 rows=19584 loops=1)
  Buffers: shared hit=320
  ->  Sort  (cost=1911.92..1960.88 rows=19584 width=20) (actual time=10.107..11.101 rows=19584 loops=1)
        Sort Key: team_id, kickoff_utc, match_id
        Sort Method: quicksort  Memory: 1687kB
        Buffers: shared hit=320
        ->  Seq Scan on mart_team_match  (cost=0.00..515.84 rows=19584 width=20) (actual time=0.006..2.421 rows=19584 loops=1)
              Buffers: shared hit=320
Planning Time: 0.060 ms
Execution Time: 19.460 ms
```

## After: materialized view with covering index

```text
WindowAgg  (cost=0.29..1101.72 rows=19584 width=24) (actual time=0.022..11.120 rows=19584 loops=1)
  Buffers: shared hit=99
  ->  Index Only Scan using idx_mart_team_match on mart_team_match  (cost=0.29..710.04 rows=19584 width=20) (actual time=0.014..2.211 rows=19584 loops=1)
        Heap Fetches: 0
        Buffers: shared hit=99
Planning Time: 0.073 ms
Execution Time: 12.170 ms
```
