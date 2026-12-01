import sqlite3
import random
import time

DB_NAME = "university.db"
NUM_STUDENTS = 100_000
NUM_ENROLLMENTS = 300_000

DEPARTMENTS = ["CS", "IT", "Math", "Physics", "Electronics", "DataScience"]
COURSES = [f"CS{100 + i}" for i in range(50)]

def build_database():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute("DROP TABLE IF EXISTS enrollments")
    cur.execute("DROP TABLE IF EXISTS students")

    cur.execute("""
        CREATE TABLE students (
            student_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            department TEXT NOT NULL,
            cgpa REAL NOT NULL,
            admission_year INTEGER NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE enrollments (
            enrollment_id INTEGER PRIMARY KEY,
            student_id INTEGER NOT NULL,
            course_code TEXT NOT NULL,
            grade_point INTEGER NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students(student_id)
        )
    """)

    start = time.perf_counter()

    students_data = [
        (
            i,
            f"Student_{i}",
            random.choice(DEPARTMENTS),
            round(random.uniform(5.0, 10.0), 2),
            random.randint(2021, 2026),
        )
        for i in range(1, NUM_STUDENTS + 1)
    ]
    cur.executemany(
        "INSERT INTO students VALUES (?, ?, ?, ?, ?)", students_data
    )

    enrollments_data = [
        (
            i,
            random.randint(1, NUM_STUDENTS),
            random.choice(COURSES),
            random.randint(4, 10),
        )
        for i in range(1, NUM_ENROLLMENTS + 1)
    ]
    cur.executemany(
        "INSERT INTO enrollments VALUES (?, ?, ?, ?)", enrollments_data
    )

    conn.commit()
    elapsed = time.perf_counter() - start
    conn.close()
    print(f"Created {DB_NAME} with {NUM_STUDENTS} students and {NUM_ENROLLMENTS} enrollments in {elapsed:.2f}s.")

if __name__ == "__main__":
    build_database()

