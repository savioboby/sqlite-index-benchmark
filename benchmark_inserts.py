import csv
import os
import platform
import random
import sqlite3
import statistics
import time

TEST_DB = "insert_bench.db"
DATASET_SIZES = [10_000, 50_000, 100_000, 500_000]
REPS = 10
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


def get_pragma_settings():
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    settings = {
        "page_size": cur.execute("PRAGMA page_size").fetchone()[0],
        "cache_size": cur.execute("PRAGMA cache_size").fetchone()[0],
        "journal_mode": cur.execute("PRAGMA journal_mode").fetchone()[0],
        "synchronous": cur.execute("PRAGMA synchronous").fetchone()[0],
    }
    conn.close()
    return settings


def run_single_insert(rows, with_indexes):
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
    conn.commit()

    # Single-transaction bulk insert (excludes dataset generation & schema creation)
    t0 = time.perf_counter()
    cur.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    elapsed_ms = (time.perf_counter() - t0) * 1000

    conn.close()
    size_mb = os.path.getsize(TEST_DB) / (1024 * 1024)
    os.remove(TEST_DB)
    return elapsed_ms, size_mb


def main():
    pragmas = get_pragma_settings()
    print("=== STANDALONE BULK INSERT BENCHMARK ===")
    print(f"OS: {platform.system()} {platform.release()} | Python: {platform.python_version()} | SQLite: {sqlite3.sqlite_version}")
    print(f"PRAGMAs: page_size={pragmas['page_size']}, cache_size={pragmas['cache_size']}, "
          f"journal_mode={pragmas['journal_mode']}, synchronous={pragmas['synchronous']}")
    print(f"Protocol: {REPS} independent fresh-DB repetitions per configuration | Single transaction (executemany + commit)\n")

    results = []
    for n in DATASET_SIZES:
        data = generate_rows(n, seed=42)

        plain_times, plain_sizes = [], []
        idx_times, idx_sizes = [], []

        for _ in range(REPS):
            t_ms, sz_mb = run_single_insert(data, with_indexes=False)
            plain_times.append(t_ms)
            plain_sizes.append(sz_mb)

            t_ms, sz_mb = run_single_insert(data, with_indexes=True)
            idx_times.append(t_ms)
            idx_sizes.append(sz_mb)

        plain_med = statistics.median(plain_times)
        plain_avg = statistics.mean(plain_times)
        idx_med = statistics.median(idx_times)
        idx_avg = statistics.mean(idx_times)
        plain_sz = statistics.median(plain_sizes)
        idx_sz = statistics.median(idx_sizes)

        slowdown_med = idx_med / plain_med
        size_growth_pct = ((idx_sz - plain_sz) / plain_sz) * 100

        results.append({
            "rows": n,
            "reps": REPS,
            "plain_avg_ms": round(plain_avg, 2),
            "plain_med_ms": round(plain_med, 2),
            "idx_avg_ms": round(idx_avg, 2),
            "idx_med_ms": round(idx_med, 2),
            "slowdown_med_x": round(slowdown_med, 2),
            "plain_size_mb": round(plain_sz, 2),
            "idx_size_mb": round(idx_sz, 2),
            "size_growth_pct": round(size_growth_pct, 1),
        })

    print(f"{'Rows':>9} | {'Plain Med':>10} | {'Plain Avg':>10} | {'Idx Med':>10} | {'Idx Avg':>10} | {'Slowdown':>8} | {'DB Size (0 -> 3 idx)':>22}")
    print("-" * 96)
    for r in results:
        sz_str = f"{r['plain_size_mb']:.2f} -> {r['idx_size_mb']:.2f} MB (+{r['size_growth_pct']:.1f}%)"
        print(f"{r['rows']:>9,} | {r['plain_med_ms']:>8.2f}ms | {r['plain_avg_ms']:>8.2f}ms | "
              f"{r['idx_med_ms']:>8.2f}ms | {r['idx_avg_ms']:>8.2f}ms | {r['slowdown_med_x']:>7.2f}x | {sz_str:>22}")

    with open("insert_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)

    print("\nSaved insert_results.csv")


if __name__ == "__main__":
    main()