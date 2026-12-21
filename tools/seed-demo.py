#!/usr/bin/env python3
"""Seeds a demo account with ten weeks of realistic training for marketing screenshots.

Usage:
    DB="$(xcrun simctl get_app_container booted boxa.dev.gymnotes.app.dev data)/Documents/SQLite/gym-notes.db"
    python3 tools/seed-demo.py --db "$DB" --user demo@example.com

The account must already exist and have signed in once, so the exercise library is
in the database. Re-running replaces this script's rows (ids >= 900000) for that
user only. Afterwards sign out and back in so the app reloads its data.

The programme is a four-day Upper/Lower split. The main lifts (fixed rep target) add
weight every session; accessories use double progression: reps climb through a range,
then the weight goes up and reps drop back by two. An off day repeats the last load. Fictional data only.
"""
import argparse
import random
import sqlite3
import sys
import uuid
from datetime import date, datetime, timedelta, timezone

SEED_ID_FLOOR = 900000
WEEKS = 10

# name, sets, start weight (kg), rep range, increment (kg)
PROGRAM = {
    "Upper A": [
        ("Bench Press", 4, 75.0, (6, 6), 2.5),
        ("Barbell Row", 4, 70.0, (8, 10), 2.5),
        ("Overhead Shoulder Press", 3, 45.0, (6, 8), 2.5),
        ("Lat Pulldown", 3, 60.0, (10, 12), 5.0),
        ("Barbell Curl", 3, 30.0, (8, 12), 2.5),
        ("Tricep Rope Pushdown", 3, 25.0, (10, 15), 2.5),
    ],
    "Lower A": [
        ("Squat", 4, 100.0, (5, 5), 2.5),
        ("Romanian Deadlift", 3, 90.0, (8, 10), 5.0),
        ("Leg Press", 3, 180.0, (10, 12), 10.0),
        ("Leg Curl (Machine)", 3, 40.0, (10, 12), 5.0),
        ("Standing Calf Raise", 4, 60.0, (12, 15), 5.0),
    ],
    "Upper B": [
        ("Incline Dumbbell Press", 4, 30.0, (8, 10), 2.0),
        ("Pull-Up", 4, 0.0, (6, 10), 0.0),
        ("Seated Cable Row", 3, 65.0, (10, 12), 5.0),
        ("Lateral Raise", 4, 10.0, (12, 15), 2.0),
        ("Face Pull", 3, 22.5, (12, 15), 2.5),
        ("Hammer Curl", 3, 16.0, (10, 12), 2.0),
    ],
    "Lower B": [
        ("Deadlift", 3, 135.0, (5, 5), 2.5),
        ("Bulgarian Split Squat", 3, 20.0, (8, 10), 2.0),
        ("Hip Thrust", 3, 100.0, (8, 10), 10.0),
        ("Leg Extension", 3, 50.0, (12, 15), 5.0),
        ("Plank", 3, 0.0, (45, 90), 0.0),
    ],
}

# weekday offset from Monday, session; the week after the one in SKIPPED loses sessions
WEEKLY_SCHEDULE = [(0, "Upper A"), (1, "Lower A"), (4, "Upper B"), (6, "Lower B")]
SHORT_WEEKS = {3: {"Lower B"}, 6: {"Upper B", "Lower B"}}  # a busy week and a trip away

NOTES = {
    ("Bench Press", 3): "Pause the first rep, elbows tucked.",
    ("Squat", 5): "Belt on for the top set. Depth felt solid.",
    ("Deadlift", 7): "Mixed grip on the last set.",
}


class Progression:
    def __init__(self, weight, rep_range, increment, timed=False):
        self.weight = weight
        self.low, self.high = rep_range
        self.increment = increment
        self.step = 5 if timed else 1
        self.reps = self.low

    def session_sets(self, set_count, rng, off_day):
        sets = []
        for index in range(set_count):
            missed_rep = off_day and index == set_count - 1
            fatigue = (index // 2 + missed_rep) * self.step
            reps = max(self.low - self.step, self.reps - fatigue)
            sets.append((self.weight, reps))
        if not off_day:
            self.advance(rng)
        return sets

    def advance(self, rng):
        if self.reps < self.high:
            self.reps = min(self.high, self.reps + self.step * rng.choice([1, 1, 2]))
        elif self.increment:
            self.weight += self.increment
            self.reps = max(self.low, self.high - 2)


def iso(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def session_dates(today):
    last_monday = today - timedelta(days=today.weekday() + 7)
    first_monday = last_monday - timedelta(weeks=WEEKS - 1)
    for week in range(WEEKS):
        monday = first_monday + timedelta(weeks=week)
        for weekday, title in WEEKLY_SCHEDULE:
            if title in SHORT_WEEKS.get(week, set()):
                continue
            yield monday + timedelta(days=weekday), title


def library_lookup(db, user):
    rows = db.execute(
        "SELECT name, id, body_part, exercise_type FROM exercises WHERE user_id = ? AND is_custom = 0",
        (user,),
    ).fetchall()
    library = {name: (exercise_id, body_part, kind) for name, exercise_id, body_part, kind in rows}
    missing = sorted({name for plan in PROGRAM.values() for name, *_ in plan} - library.keys())
    if missing:
        sys.exit(f"error: exercises not in {user}'s library: {', '.join(missing)}")
    return library


def clear_previous_seed(db, user):
    workout_ids = "SELECT id FROM completed_workouts WHERE user_id = ? AND id >= ?"
    exercise_ids = f"SELECT id FROM completed_exercises WHERE workout_id IN ({workout_ids})"
    template_ids = "SELECT id FROM workout_templates WHERE user_id = ? AND id >= ?"
    params = (user, SEED_ID_FLOOR)
    db.execute(f"DELETE FROM completed_sets WHERE exercise_id IN ({exercise_ids})", params)
    db.execute(f"DELETE FROM completed_exercises WHERE workout_id IN ({workout_ids})", params)
    db.execute(workout_ids.replace("SELECT id", "DELETE"), params)
    db.execute(f"DELETE FROM workout_templates_exercises WHERE template_id IN ({template_ids})", params)
    db.execute(template_ids.replace("SELECT id", "DELETE"), params)


def next_ids(db):
    def floor_for(table):
        (current,) = db.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()
        return max(current + 1, SEED_ID_FLOOR)

    return {table: floor_for(table) for table in (
        "completed_workouts", "completed_exercises", "completed_sets",
        "workout_templates", "workout_templates_exercises",
    )}


def seed(db, user, today):
    rng = random.Random(7)
    library = library_lookup(db, user)
    clear_previous_seed(db, user)
    ids = next_ids(db)
    now = iso(datetime.now(timezone.utc))

    def take(table):
        value = ids[table]
        ids[table] += 1
        return value

    for position, (title, plan) in enumerate(PROGRAM.items()):
        template_id = take("workout_templates")
        db.execute(
            "INSERT INTO workout_templates (id, title, user_id, type, position, sync_id, updated_at)"
            " VALUES (?, ?, ?, 'custom', ?, ?, ?)",
            (template_id, title, user, position, str(uuid.uuid4()), now),
        )
        for name, set_count, *_ in plan:
            exercise_id, body_part, _ = library[name]
            db.execute(
                "INSERT INTO workout_templates_exercises"
                " (id, name, body_part, template_id, sets_amount, exercise_id, sync_id, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (take("workout_templates_exercises"), name, body_part, template_id, set_count,
                 exercise_id, str(uuid.uuid4()), now),
            )

    progressions = {
        name: Progression(weight, rep_range, increment, timed=library[name][2] == "duration")
        for plan in PROGRAM.values() for name, _, weight, rep_range, increment in plan
    }
    appearances = {}
    workouts = 0
    for day, title in session_dates(today):
        start = datetime(day.year, day.month, day.day, 17, rng.randint(5, 50), rng.randint(0, 59),
                         rng.randint(0, 999) * 1000, tzinfo=timezone.utc)
        minutes = rng.randint(52, 74)
        workout_id = take("completed_workouts")
        db.execute(
            "INSERT INTO completed_workouts (id, title, user_id, date, elapsed_time, sync_id, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (workout_id, title, user, iso(start + timedelta(minutes=minutes)),
             f"{minutes // 60:02d}:{minutes % 60:02d}:{rng.randint(0, 59):02d}", str(uuid.uuid4()), now),
        )
        off_day = rng.random() < 0.12
        for name, set_count, *_ in PROGRAM[title]:
            appearances[name] = appearances.get(name, 0) + 1
            base_id, _, kind = library[name]
            completed_id = take("completed_exercises")
            db.execute(
                "INSERT INTO completed_exercises"
                " (id, name, workout_id, base_exercise_id, note, exercise_type, sync_id, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (completed_id, name, workout_id, base_id, NOTES.get((name, appearances[name])), kind,
                 str(uuid.uuid4()), now),
            )
            sets = progressions[name].session_sets(set_count, rng, off_day)
            for order, (weight, reps) in enumerate(sets, start=1):
                duration = reps if kind == "duration" else None
                db.execute(
                    "INSERT INTO completed_sets"
                    " (id, set_order, weight, reps, exercise_id, duration, sync_id, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (take("completed_sets"), order, weight, 0 if duration else reps, completed_id,
                     duration, str(uuid.uuid4()), now),
                )
        workouts += 1
    return workouts


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", required=True, help="path to the app's gym-notes.db")
    parser.add_argument("--user", required=True, help="email of the signed-in demo account")
    args = parser.parse_args()

    db = sqlite3.connect(args.db)
    with db:
        workouts = seed(db, args.user, date.today())
    print(f"Seeded {workouts} workouts and {len(PROGRAM)} templates for {args.user}.")


if __name__ == "__main__":
    main()
