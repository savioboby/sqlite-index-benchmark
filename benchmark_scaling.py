import csv
import os
import random
import sqlite3
import statistics
import time

TEST_DB = "scaling_bench.db"
DATASET_SIZES = [10_000, 50_000, 100_000, 500_000]
RUNS = 15
WARMUPS = 2
DEPARTMENTS = ["CS", "IT", "Math", "Physics", "Electronics", "DataScience"]


def generate_rows(n, seed=42):
    rng = random.Random(seed)
    return [
        (
            i,
            f"Student_{i}",
            rng.choice(DEPARTMENTS),
            round(rng.uniform(5.0, 10.0), 2),
            rng.randint(2021, 2026),
        )
        for i in range(1, n + 1)
    ]


def time_query(cur, sql, params, runs=RUNS, warmups=WARMUPS):
    for _ in range(warmups):
        rows = cur.execute(sql, params).fetchall()
    timings_ms = []
    for _ in range(runs):
        t0 = time.perf_counter()
        rows = cur.execute(sql, params).fetchall()
        timings_ms.append((time.perf_counter() - t0) * 1000)
    return {
        "rows": len(rows),
        "avg_ms": statistics.mean(timings_ms),
        "median_ms": statistics.median(timings_ms),
    }


def build_and_time_insert(rows, with_indexes):
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    conn = sqlite3.connect(TEST_DB)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE students (
            student_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            department TEXT NOT NULL,
            cgpa REAL NOT NULL,
            admission_year INTEGER NOT NULL
        )
    """)
    if with_indexes:
        cur.execute("CREATE INDEX idx_name ON students(name)")
        cur.execute("CREATE INDEX idx_dept_cgpa ON students(department, cgpa)")
        cur.execute("CREATE INDEX idx_cgpa ON students(cgpa)")

    t0 = time.perf_counter()
    cur.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    elapsed_ms = (time.perf_counter() - t0) * 1000
    return conn, elapsed_ms


def run_scaling_benchmark():
    print(f"=== 1. SCALING & INSERT BENCHMARK ({RUNS} timed runs + {WARMUPS} warmups per query) ===\n")
    scaling_rows = []

    for n in DATASET_SIZES:
        data = generate_rows(n)
        target_name = f"Student_{int(n * 0.75)}"

        # Unindexed insert + query
        conn, insert_plain_ms = build_and_time_insert(data, with_indexes=False)
        cur = conn.cursor()
        q1_plain = time_query(cur, "SELECT * FROM students WHERE name = ?", (target_name,))
        q2_plain = time_query(cur, "SELECT COUNT(*) FROM students WHERE department = ? AND cgpa >= ?", ("CS", 9.5))
        conn.close()

        # Indexed insert + query
        conn, insert_idx_ms = build_and_time_insert(data, with_indexes=True)
        cur = conn.cursor()
        q1_idx = time_query(cur, "SELECT * FROM students WHERE name = ?", (target_name,))
        q2_idx = time_query(cur, "SELECT COUNT(*) FROM students WHERE department = ? AND cgpa >= ?", ("CS", 9.5))
        conn.close()

        scaling_rows.append({
            "rows": n,
            "runs": RUNS,
            "insert_plain_ms": round(insert_plain_ms, 2),
            "insert_idx_ms": round(insert_idx_ms, 2),
            "insert_slowdown_x": round(insert_idx_ms / insert_plain_ms, 2),
            "q1_plain_avg_ms": round(q1_plain["avg_ms"], 4),
            "q1_plain_med_ms": round(q1_plain["median_ms"], 4),
            "q1_idx_avg_ms": round(q1_idx["avg_ms"], 4),
            "q1_idx_med_ms": round(q1_idx["median_ms"], 4),
            "q1_speedup_med_x": round(q1_plain["median_ms"] / q1_idx["median_ms"], 1),
            "q2_plain_avg_ms": round(q2_plain["avg_ms"], 4),
            "q2_plain_med_ms": round(q2_plain["median_ms"], 4),
            "q2_idx_avg_ms": round(q2_idx["avg_ms"], 4),
            "q2_idx_med_ms": round(q2_idx["median_ms"], 4),
            "q2_speedup_med_x": round(q2_plain["median_ms"] / q2_idx["median_ms"], 1),
        })

    print("Exact Lookup (WHERE name = ?) — Unindexed vs. Indexed:")
    print(f"{'Rows':>9} | {'Scan Avg':>9} | {'Scan Med':>9} | {'Idx Avg':>8} | {'Idx Med':>8} | {'Speedup':>8}")
    print("-" * 66)
    for r in scaling_rows:
        print(f"{r['rows']:>9,} | {r['q1_plain_avg_ms']:>8.3f}ms | {r['q1_plain_med_ms']:>8.3f}ms | "
              f"{r['q1_idx_avg_ms']:>7.3f}ms | {r['q1_idx_med_ms']:>7.3f}ms | {r['q1_speedup_med_x']:>7.1f}x")

    print("\nComposite Covering Query (WHERE department='CS' AND cgpa>=9.5):")
    print(f"{'Rows':>9} | {'Scan Avg':>9} | {'Scan Med':>9} | {'Idx Avg':>8} | {'Idx Med':>8} | {'Speedup':>8}")
    print("-" * 66)
    for r in scaling_rows:
        print(f"{r['rows']:>9,} | {r['q2_plain_avg_ms']:>8.3f}ms | {r['q2_plain_med_ms']:>8.3f}ms | "
              f"{r['q2_idx_avg_ms']:>7.3f}ms | {r['q2_idx_med_ms']:>7.3f}ms | {r['q2_speedup_med_x']:>7.1f}x")

    print("\nBulk INSERT Performance (0 indexes vs. 3 secondary indexes):")
    print(f"{'Rows':>9} | {'No Index':>10} | {'3 Indexes':>10} | {'Slowdown':>9}")
    print("-" * 48)
    for r in scaling_rows:
        print(f"{r['rows']:>9,} | {r['insert_plain_ms']:>8.2f}ms | {r['insert_idx_ms']:>8.2f}ms | {r['insert_slowdown_x']:>8.2f}x")

    with open("scaling_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=scaling_rows[0].keys())
        writer.writeheader()
        writer.writerows(scaling_rows)

    return scaling_rows


def run_selectivity_benchmark(n=100_000):
    print(f"\n=== 2. INDEX SELECTIVITY BENCHMARK (n={n:,}, SELECT * WHERE cgpa >= threshold, {RUNS} runs) ===\n")
    data = generate_rows(n)
    conn, _ = build_and_time_insert(data, with_indexes=True)
    cur = conn.cursor()

    # CGPA is uniform in [5.0, 10.0], so these thresholds map to ~1%, 5%, 10%, 25%, 50%, 80%
    thresholds = [9.95, 9.75, 9.50, 8.75, 7.50, 6.00]
    selectivity_rows = []

    print(f"{'Threshold':>9} | {'Matched':>8} | {'Select.%':>8} | {'Scan Med':>9} | {'Idx Med':>9} | {'Idx vs Scan':>11}")
    print("-" * 70)

    for thresh in thresholds:
        scan = time_query(cur, "SELECT * FROM students NOT INDEXED WHERE cgpa >= ?", (thresh,))
        idx = time_query(cur, "SELECT * FROM students INDEXED BY idx_cgpa WHERE cgpa >= ?", (thresh,))
        pct = (scan["rows"] / n) * 100
        ratio = scan["median_ms"] / idx["median_ms"]

        print(f"cgpa>={thresh:<4.2f} | {scan['rows']:>8,} | {pct:>7.1f}% | "
              f"{scan['median_ms']:>8.3f}ms | {idx['median_ms']:>8.3f}ms | {ratio:>10.2f}x")

        selectivity_rows.append({
            "threshold": thresh,
            "matched_rows": scan["rows"],
            "selectivity_pct": round(pct, 2),
            "scan_avg_ms": round(scan["avg_ms"], 4),
            "scan_med_ms": round(scan["median_ms"], 4),
            "idx_avg_ms": round(idx["avg_ms"], 4),
            "idx_med_ms": round(idx["median_ms"], 4),
            "speedup_med_x": round(ratio, 2),
        })

    conn.close()
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)

    with open("selectivity_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=selectivity_rows[0].keys())
        writer.writeheader()
        writer.writerows(selectivity_rows)


if __name__ == "__main__":
    run_scaling_benchmark()
    run_selectivity_benchmark()
    print("\nSaved scaling_results.csv and selectivity_results.csv")