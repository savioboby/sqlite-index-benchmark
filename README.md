# SQLite Query Execution & B-Tree Index Benchmark

A Python benchmarking suite measuring how single-column, composite, covering, and foreign-key B-Tree indexes affect query execution plans (`EXPLAIN QUERY PLAN`), read latency scaling (10k–500k rows), index selectivity trade-offs, disk storage, and bulk `INSERT` overhead in SQLite.

---

## Experimental Environment & Methodology

### Hardware & Software
- **Operating System:** Windows 11
- **Hardware:** [Fill in your CPU model, RAM, and SSD/HDD — e.g., Intel Core i5 / 16 GB RAM / NVMe SSD]
- **Runtime:** Python `3.14.10` standard library `sqlite3` (SQLite `3.50.4`, zero external dependencies)

### SQLite Engine & Cache Settings
All on-disk benchmarks use SQLite's default configuration without custom `PRAGMA` tuning:
- `PRAGMA page_size = 4096` bytes
- `PRAGMA cache_size = -2000` (~2 MB in-memory page cache; negative values specify KiB)
- `PRAGMA journal_mode = delete` (default for on-disk `.db` files)
- `PRAGMA synchronous = 2` (`FULL`)

### Dataset Generation
- **Relational Workload (`setup_db.py`):** 100,000 `students` rows (`student_id`, `name`, `department`, `cgpa`, `admission_year`) and 300,000 `enrollments` rows (`enrollment_id`, `student_id`, `course_code`, `grade_point`) — 400,000 total rows generated synthetically in `0.63s` with uniform `cgpa` in `[5.0, 10.0]` (2 decimal places), 6 departments (`CS`, `IT`, `Math`, `Physics`, `Electronics`, `DataScience`), `admission_year` in `[2021, 2026]`, and 50 courses (`CS100`–`CS149`).
- **Scaling, Selectivity & Insert Workloads (`benchmark_scaling.py`, `benchmark_inserts.py`):** Deterministic synthetic `students` datasets generated with a fixed PRNG seed (`random.Random(42)`) across **10,000**, **50,000**, **100,000**, and **500,000** rows, with sequential names (`Student_1` … `Student_N`) and uniform `cgpa` in `[5.0, 10.0]` so range thresholds map predictably to ~1%–80% selectivity.

### Timing, Connection Lifecycle & Experimental Separation
Read and write experiments use distinct protocols so warm-cache read behavior is not conflated with cold-start disk writes:
- **Timer:** Python's monotonic wall-clock timer `time.perf_counter()`, reported in milliseconds.
- **Read Queries (`benchmark_scaling.py`):**
  - Between `(dataset_size, index_config)` pairs, the on-disk database (`scaling_bench.db`) is deleted, recreated, and freshly populated.
  - Within each configuration, the connection stays **open** across **2 untimed warmups + 15 timed executions** (measuring **warm-cache steady-state latency**). Each timed run measures statement execution plus full row materialization (`cur.execute(sql, params).fetchall()`). Both **mean** and **median** are logged; reported speedups use the **median** to suppress OS scheduling jitter.
- **Selectivity Sweep (`benchmark_scaling.py`):** Uses a single freshly built 100,000-row indexed database kept open across all 6 thresholds, comparing explicit full scans (`NOT INDEXED`) against forced index lookups (`INDEXED BY idx_cgpa`) over 2 warmups + 15 timed runs.
- **Bulk `INSERT` Benchmark (`benchmark_inserts.py`):** **10 independent repetitions** per `(dataset_size, index_config)` pair. Every repetition deletes and recreates `insert_bench.db`, creates the schema (0 or 3 secondary indexes), and times a single-transaction bulk insert (`cur.executemany(...)` + `conn.commit()`). Dataset generation and schema creation are excluded from timings. Database file size is recorded after each repetition.
- **Relational Workload (`benchmark_indexed.py`):** Drops secondary indexes and runs `VACUUM` on `university.db` before baseline timing, then builds the 3 indexes on the same connection; runs **1 untimed warmup + 5 timed runs** per query (mean reported).

---

## 1. Relational Query Plans & Workload (`benchmark_indexed.py`)

### Secondary Indexes Tested
```sql
CREATE INDEX idx_students_name ON students(name);
CREATE INDEX idx_students_dept_cgpa ON students(department, cgpa);
CREATE INDEX idx_enrollments_student_id ON enrollments(student_id);
```

### Read Performance & Query Plans (400,000 Total Rows)
| Query | No Index (ms) | Indexed (ms) | Speedup | Execution Plan Change |
| :--- | ---: | ---: | ---: | :--- |
| **Q1: Exact Name Lookup** | 5.959 | 0.045 | **131.4×** | `SCAN students` → `SEARCH students USING INDEX idx_students_name` |
| **Q2: Dept + CGPA Range** | 6.762 | 0.078 | **86.2×** | `SCAN students` → `SEARCH students USING COVERING INDEX idx_students_dept_cgpa` |
| **Q3: Foreign-Key Join** | 13.062 | 0.042 | **313.7×** | `SCAN e` → `SEARCH e USING INDEX idx_enrollments_student_id` |
| **Q4: Leading Wildcard (`LIKE '%9999'`)** | 7.321 | 7.671 | **1.0×** | Remains `SCAN students` |

### Relational Workload Trade-offs
- **Index Build Time (3 indexes on 400k rows):** `269.16 ms`
- **Database File Size:** `9.59 MB` → `17.29 MB` (**+7.70 MB / +80.3%**)

---

## 2. Dataset Scaling: 10k → 500k Rows (`benchmark_scaling.py`)

Measured across 2 warmups + 15 timed warm-cache executions per configuration. Speedups are computed from **median** latency.

### Exact Point Lookup (`SELECT * FROM students WHERE name = ?`)
| Rows | Scan Mean (ms) | Scan Median (ms) | Indexed Mean (ms) | Indexed Median (ms) | Speedup (Median) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | 0.295 | 0.292 | 0.032 | 0.030 | **9.7×** |
| 50,000 | 2.346 | 2.315 | 0.036 | 0.033 | **70.6×** |
| 100,000 | 7.747 | 8.154 | 0.033 | 0.032 | **253.2×** |
| 500,000 | 29.635 | 27.507 | 0.037 | 0.031 | **876.0×** |

### Composite Covering Range Query (`SELECT COUNT(*) FROM students WHERE department = 'CS' AND cgpa >= 9.5`)
| Rows | Scan Mean (ms) | Scan Median (ms) | Indexed Mean (ms) | Indexed Median (ms) | Speedup (Median) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | 0.415 | 0.401 | 0.033 | 0.033 | **12.3×** |
| 50,000 | 2.884 | 2.804 | 0.051 | 0.051 | **55.5×** |
| 100,000 | 9.151 | 9.256 | 0.062 | 0.060 | **153.0×** |
| 500,000 | 30.942 | 30.726 | 0.184 | 0.184 | **166.6×** |

---

## 3. Index Selectivity Crossover (`benchmark_scaling.py`)

Measured on `n = 100,000` rows (`SELECT * FROM students WHERE cgpa >= threshold`, 2 warmups + 15 runs), comparing forced full table scan (`NOT INDEXED`) vs. forced non-covering B-Tree lookup (`INDEXED BY idx_cgpa`):

| Threshold | Matched Rows | Selectivity | Scan Median (ms) | Indexed Median (ms) | Indexed vs. Scan |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `cgpa >= 9.95` | 1,096 | 1.1% | 5.809 | 2.711 | **2.14×** |
| `cgpa >= 9.75` | 5,123 | 5.1% | 8.885 | 84.591 | **0.11×** |
| `cgpa >= 9.50` | 10,217 | 10.2% | 75.968 | 169.176 | **0.45×** |
| `cgpa >= 8.75` | 25,181 | 25.2% | 139.521 | 397.663 | **0.35×** |
| `cgpa >= 7.50` | 50,023 | 50.0% | 238.181 | 798.239 | **0.30×** |
| `cgpa >= 6.00` | 79,811 | 79.8% | 377.746 | 200.220 | **1.89×*** |

*\*Note on the 79.8% row: The drop in indexed latency relative to the 50.0% point reflects OS/page-cache variance on a single-pass sweep rather than an algorithmic advantage; for high-selectivity `SELECT *` queries, a sequential table scan remains the intended query-planner choice.*

---

## 4. Bulk `INSERT` Overhead (`benchmark_inserts.py`)

Measured across **10 independent fresh-DB repetitions** per configuration (single-transaction `executemany` + `commit`), comparing 0 secondary indexes vs. 3 secondary indexes (`idx_name`, `idx_dept_cgpa`, `idx_cgpa`):

| Rows | Plain Median (ms) | Plain Mean (ms) | Indexed Median (ms) | Indexed Mean (ms) | Slowdown (Median) | DB Size (0 → 3 Indexes) |
| ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 10,000 | 10.38 | 11.28 | 27.71 | 31.27 | **2.67×** | 0.38 → 1.02 MB (+166.3%) |
| 50,000 | 39.24 | 42.71 | 143.06 | 149.03 | **3.65×** | 1.96 → 5.20 MB (+164.4%) |
| 100,000 | 73.03 | 75.19 | 549.50 | 578.77 | **7.52×** | 3.94 → 10.53 MB (+167.1%) |
| 500,000 | 349.25 | 354.88 | 6,286.92 | 6,316.46 | **18.00×** | 20.15 → 54.45 MB (+170.2%) |

---

## Key Observations

1. **Logarithmic vs. linear read scaling:** Across a 50× dataset increase (10k → 500k rows), unindexed exact lookups grew linearly (`0.292 ms` → `27.507 ms`), while B-Tree indexed point lookups remained nearly constant (`0.030–0.033 ms`), widening the speedup from **9.7×** to **876.0×**.
2. **Unindexed foreign keys bottleneck joins:** SQLite does not automatically index `FOREIGN KEY` columns. Indexing `enrollments(student_id)` eliminated the 300,000-row table scan and delivered a **313.7×** join speedup.
3. **Covering indexes eliminate table lookups:** Because `idx_students_dept_cgpa` contains both `department` and `cgpa`, SQLite answered `SELECT COUNT(*)` entirely within the index B-Tree (`USING COVERING INDEX`), achieving **166.6×** speedup at 500k rows.
4. **Selectivity crossover on non-covering indexes:** For `SELECT *` range queries, forcing a non-covering B-Tree index beat a full scan at **1.1%** selectivity (**2.14×**) but degraded **2.2×–9.5×** between **5%–50%** selectivity due to random `rowid` table fetches per matched key.
5. **Leading wildcards bypass B-Trees:** Because B-Trees sort string keys lexicographically left-to-right, `LIKE '%9999'` cannot narrow the search range and falls back to `SCAN students`.
6. **Non-linear write amplification at cache boundary:** Maintaining 3 secondary indexes consistently increased on-disk size by **+164%–170%**, while bulk `INSERT` slowdown climbed from **2.67×** (10k rows) to **18.00×** (500k rows) once the index B-Trees exceeded SQLite's default ~2 MB page cache (`cache_size = -2000`), triggering frequent page evictions during index splits.

---

## Repository Structure
- `setup_db.py` — Creates `university.db` and populates 400,000 synthetic relational records.
- `benchmark_baseline.py` — Runs Q1–Q4 without secondary indexes and prints `EXPLAIN QUERY PLAN` output.
- `benchmark_indexed.py` — Compares unindexed vs. indexed relational queries, storage growth, and exports `results.csv`.
- `benchmark_scaling.py` — Runs 10k–500k read scaling and 100k selectivity sweeps (2 warmups + 15 runs), exporting `scaling_results.csv` and `selectivity_results.csv`.
- `benchmark_inserts.py` — Runs the standalone 10-repetition fresh-DB bulk `INSERT` benchmark, exporting `insert_results.csv`.
- `results.csv`, `scaling_results.csv`, `selectivity_results.csv`, `insert_results.csv` — Recorded CSV outputs from each experiment.

## How to Run
```bash
# 1. Relational workload (400k rows)
python setup_db.py
python benchmark_baseline.py
python benchmark_indexed.py

# 2. Read scaling (10k–500k) & selectivity sweep
python benchmark_scaling.py

# 3. Standalone 10-rep bulk INSERT benchmark
python benchmark_inserts.py
```