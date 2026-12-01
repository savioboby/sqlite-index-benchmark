import csv
import os
import random
import sqlite3
import time

DB_NAME = "university.db"
WRITE_TEST_DB = "write_overhead_test.db"
RUNS = 5

QUERIES = [
    (
        "Q1: Exact Name Lookup",
        "SELECT * FROM students WHERE name = ?",
        ("Student_75000",),
    ),
    (
        "Q2: Dept + CGPA Range",
        "SELECT COUNT(*) FROM students WHERE department = ? AND cgpa >= ?",
        ("CS", 9.5),
    ),
    (
        "Q3: Foreign-Key Join",
        """
        SELECT s.name, e.course_code, e.grade_point
        FROM students s
        JOIN enrollments e ON s.student_id = e.student_id
        WHERE s.student_id = ?
        """,
        (42000,),
    ),
    (
        "Q4: Leading Wildcard Trap",
        "SELECT * FROM students WHERE name LIKE ?",
        ("%9999",),
    ),
]

INDEXES = [
    ("idx_students_name", "CREATE INDEX idx_students_name ON students(name)"),
    ("idx_students_dept_cgpa", "CREATE INDEX idx_students_dept_cgpa ON students(department, cgpa)"),
    ("idx_enrollments_student_id", "CREATE INDEX idx_enrollments_student_id ON enrollments(student_id)"),
]


def measure_queries(cur):
    results = {}
    for label, sql, params in QUERIES:
        plan_rows = cur.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
        plan_text = " -> ".join(row[3] for row in plan_rows)

        # Warmup run
        cur.execute(sql, params).fetchall()

        timings_ms = []
        for _ in range(RUNS):
            start = time.perf_counter()
            cur.execute(sql, params).fetchall()
            timings_ms.append((time.perf_counter() - start) * 1000)

        results[label] = {
            "plan": plan_text,
            "avg_ms": sum(timings_ms) / len(timings_ms),
        }
    return results


def measure_write_overhead(num_rows=100_000):
    departments = ["CS", "IT", "Math", "Physics", "Electronics", "DataScience"]
    sample_rows = [
        (
            i,
            f"Student_{i}",
            random.choice(departments),
            round(random.uniform(5.0, 10.0), 2),
            random.randint(2021, 2026),
        )
        for i in range(1, num_rows + 1)
    ]

    def time_insert(with_indexes):
        if os.path.exists(WRITE_TEST_DB):
            os.remove(WRITE_TEST_DB)
        conn = sqlite3.connect(WRITE_TEST_DB)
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

        start = time.perf_counter()
        cur.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?)", sample_rows)
        conn.commit()
        elapsed_ms = (time.perf_counter() - start) * 1000
        conn.close()
        os.remove(WRITE_TEST_DB)
        return elapsed_ms

    plain_ms = time_insert(with_indexes=False)
    indexed_ms = time_insert(with_indexes=True)
    return plain_ms, indexed_ms


def main():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    # 1. Reset to clean unindexed baseline so the script is always repeatable
    for idx_name, _ in INDEXES:
        cur.execute(f"DROP INDEX IF EXISTS {idx_name}")
    conn.commit()
    cur.execute("VACUUM")

    base_size_mb = os.path.getsize(DB_NAME) / (1024 * 1024)
    baseline = measure_queries(cur)

    # 2. Build secondary indexes and measure build time + disk growth
    idx_start = time.perf_counter()
    for _, create_sql in INDEXES:
        cur.execute(create_sql)
    conn.commit()
    idx_build_ms = (time.perf_counter() - idx_start) * 1000

    indexed_size_mb = os.path.getsize(DB_NAME) / (1024 * 1024)
    indexed = measure_queries(cur)
    conn.close()

    # 3. Print read comparison table & save results.csv
    print(f"Storage: {base_size_mb:.2f} MB -> {indexed_size_mb:.2f} MB "
          f"(+{indexed_size_mb - base_size_mb:.2f} MB / "
          f"+{((indexed_size_mb - base_size_mb) / base_size_mb) * 100:.1f}%)")
    print(f"Index creation time (3 indexes): {idx_build_ms:.2f} ms\n")

    header = f"{'Query':<28} | {'No Index (ms)':>13} | {'Indexed (ms)':>12} | {'Speedup':>9}"
    print(header)
    print("-" * len(header))

    csv_rows = []
    for label, _, _ in QUERIES:
        b_ms = baseline[label]["avg_ms"]
        i_ms = indexed[label]["avg_ms"]
        speedup = b_ms / i_ms if i_ms > 0 else float("inf")
        print(f"{label:<28} | {b_ms:>13.3f} | {i_ms:>12.3f} | {speedup:>8.1f}x")
        print(f"   Before: {baseline[label]['plan']}")
        print(f"   After : {indexed[label]['plan']}\n")

        csv_rows.append({
            "query": label,
            "baseline_ms": round(b_ms, 4),
            "indexed_ms": round(i_ms, 4),
            "speedup_x": round(speedup, 2),
            "plan_before": baseline[label]["plan"],
            "plan_after": indexed[label]["plan"],
        })

    with open("results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=csv_rows[0].keys())
        writer.writeheader()
        writer.writerows(csv_rows)

    # 4. Measure bulk INSERT overhead with vs. without indexes
    plain_write_ms, indexed_write_ms = measure_write_overhead()
    slowdown = indexed_write_ms / plain_write_ms
    print(f"Write Overhead (100,000 INSERTs): "
          f"{plain_write_ms:.2f} ms (no index) -> {indexed_write_ms:.2f} ms (2 indexes) "
          f"[{slowdown:.2f}x slower]")
    print("Saved detailed benchmark output to results.csv")


if __name__ == "__main__":
    main()