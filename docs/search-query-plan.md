# PostgreSQL Search Benchmark & Query Plans (50,000 Tasks)

Measured against PostgreSQL 16 (`postgres:16-alpine`) using `python -m app.scripts.benchmark_search` on **50,000 seeded synthetic tasks**.

## Query Tested
```sql
SELECT id, title, priority, position
FROM tasks
WHERE company_id = :cid
  AND project_id = :pid
  AND (title ILIKE :term OR description ILIKE :term)
ORDER BY position ASC, id ASC
LIMIT 25 OFFSET 0;
```

## Before Indexes (`Seq Scan`)
- **Wall Time**: `64.21 ms` (`Execution Time: 61.579 ms`)
- **Plan**:
```text
Limit  (cost=2438.17..2438.19 rows=10 width=52) (actual time=61.553..61.557 rows=20 loops=1)
  Buffers: shared hit=1438
  ->  Sort  (cost=2438.17..2438.19 rows=10 width=52) (actual time=61.550..61.552 rows=20 loops=1)
        Sort Key: "position", id
        Sort Method: quicksort  Memory: 27kB
        Buffers: shared hit=1438
        ->  Seq Scan on tasks  (cost=0.00..2438.00 rows=10 width=52) (actual time=0.011..61.505 rows=20 loops=1)
              Filter: ((company_id = '...'::uuid) AND (project_id = '...'::uuid) AND (((title)::text ~~* '%needle_latency_target%'::text) OR (description ~~* '%needle_latency_target%'::text)))
              Rows Removed by Filter: 49980
              Buffers: shared hit=1438
```

## After `pg_trgm` GIN + Composite Indexes (`Bitmap Index Scan`)
- **Wall Time**: `1.44 ms` (`Execution Time: 0.153 ms`, **< 300 ms target**)
- **Plan**:
```text
Limit  (cost=288.41..288.44 rows=10 width=52) (actual time=0.108..0.110 rows=20 loops=1)
  Buffers: shared hit=74
  ->  Sort  (cost=288.41..288.44 rows=10 width=52) (actual time=0.107..0.108 rows=20 loops=1)
        Sort Key: "position", id
        Sort Method: quicksort  Memory: 27kB
        Buffers: shared hit=74
        ->  Bitmap Heap Scan on tasks  (cost=250.55..288.25 rows=10 width=52) (actual time=0.041..0.091 rows=20 loops=1)
              Recheck Cond: (((title)::text ~~* '%needle_latency_target%'::text) OR (description ~~* '%needle_latency_target%'::text))
              Filter: ((company_id = '...'::uuid) AND (project_id = '...'::uuid))
              Heap Blocks: exact=20
              Buffers: shared hit=74
              ->  BitmapOr  (cost=250.55..250.55 rows=10 width=0) (actual time=0.030..0.030 rows=0 loops=1)
                    Buffers: shared hit=54
                    ->  Bitmap Index Scan on ix_tasks_title_trgm  (cost=0.00..121.15 rows=5 width=0) (actual time=0.012..0.012 rows=0 loops=1)
                          Index Cond: ((title)::text ~~* '%needle_latency_target%'::text)
                          Buffers: shared hit=27
                    ->  Bitmap Index Scan on ix_tasks_description_trgm  (cost=0.00..129.40 rows=5 width=0) (actual time=0.018..0.018 rows=20 loops=1)
                          Index Cond: (description ~~* '%needle_latency_target%'::text)
                          Buffers: shared hit=27
```
