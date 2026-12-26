import os
from datetime import datetime
from getpass import getpass

import psycopg
from psycopg.rows import dict_row
from flask import Flask, render_template, request, redirect, url_for, flash

app = Flask(__name__)
app.secret_key = os.urandom(16)

# the password is asked at start, so it never ends up in GitHub
PASSWORD = os.environ.get("PGPASSWORD") or getpass("PostgreSQL password: ")


def get_connection():
    # leaving a "with" block commits; an error inside it rolls back
    return psycopg.connect(
        host="localhost", port=5432, dbname="coworking",
        user="postgres", password=PASSWORD, row_factory=dict_row,
    )


def query(sql, params=None):
    with get_connection() as conn:
        return conn.execute(sql, params).fetchall()


def log_action(conn, booking_id, action):
    # uses the caller's connection: the change and its log are saved together
    conn.execute("INSERT INTO activity_log (booking_id, action) VALUES (%s, %s)",
                 (booking_id, action))


@app.route("/")
def dashboard():
    stats = query("""
        SELECT (SELECT COUNT(*) FROM members) AS members,
               (SELECT COUNT(*) FROM bookings
                 WHERE status = 'confirmed' AND end_time > LOCALTIMESTAMP) AS upcoming,
               (SELECT COALESCE(SUM(amount), 0) FROM payments) AS revenue,
               (SELECT COUNT(*) FROM subscriptions WHERE status = 'active') AS active
    """)[0]
    upcoming = query("""
        SELECT m.full_name, s.space_name, br.branch_name, b.start_time, b.end_time
        FROM bookings b
        JOIN members m   ON m.member_id = b.member_id
        JOIN spaces s    ON s.space_id = b.space_id
        JOIN branches br ON br.branch_id = s.branch_id
        WHERE b.status = 'confirmed' AND b.end_time > LOCALTIMESTAMP
        ORDER BY b.start_time LIMIT 6
    """)
    return render_template("dashboard.html", stats=stats, upcoming=upcoming)


@app.route("/bookings")
def bookings():
    status = request.args.get("status", "")
    rows = query("""
        SELECT b.booking_id, m.full_name, s.space_name, br.branch_name,
               b.start_time, b.end_time, b.status,
               EXISTS (SELECT 1 FROM payments p
                       WHERE p.booking_id = b.booking_id) AS paid
        FROM bookings b
        JOIN members m   ON m.member_id = b.member_id
        JOIN spaces s    ON s.space_id = b.space_id
        JOIN branches br ON br.branch_id = s.branch_id
        WHERE %(status)s = '' OR b.status = %(status)s
        ORDER BY b.start_time DESC
    """, {"status": status})
    return render_template("bookings.html", bookings=rows, status=status)


@app.post("/bookings/<int:booking_id>/cancel")
def cancel(booking_id):
    with get_connection() as conn:
        changed = conn.execute("""
            UPDATE bookings SET status = 'cancelled'
            WHERE booking_id = %s AND status = 'confirmed'
        """, (booking_id,)).rowcount
        if changed:
            log_action(conn, booking_id, "cancelled")
    if changed:
        flash(f"Booking #{booking_id} cancelled.", "ok")
    else:
        flash("Only confirmed bookings can be cancelled.", "error")
    return redirect(url_for("bookings"))


def read_slot(values):
    """Return (start, end) from the form, or None if the values are not usable."""
    try:
        start = datetime.fromisoformat(f"{values['date']} {values['start']}")
        end = datetime.fromisoformat(f"{values['date']} {values['end']}")
    except (KeyError, ValueError):
        return None
    if end <= start or start < datetime.now():
        return None
    return start, end


@app.route("/book")
def book():
    slot = read_slot(request.args)
    spaces = None
    if slot:
        start, end = slot
        spaces = query("""
            SELECT s.space_id, s.space_name, s.space_type, s.capacity, br.branch_name,
                   ROUND(s.hourly_rate * EXTRACT(EPOCH FROM
                         (%(end)s::timestamp - %(start)s::timestamp)) / 3600, 2) AS price,
                   (SELECT STRING_AGG(a.amenity_name, ', ' ORDER BY a.amenity_name)
                      FROM space_amenities sa
                      JOIN amenities a ON a.amenity_id = sa.amenity_id
                     WHERE sa.space_id = s.space_id) AS amenities
            FROM spaces s
            JOIN branches br ON br.branch_id = s.branch_id
            WHERE s.is_active
              AND NOT EXISTS (
                  SELECT 1 FROM bookings b
                  WHERE b.space_id = s.space_id AND b.status <> 'cancelled'
                    AND b.start_time < %(end)s AND b.end_time > %(start)s)
            ORDER BY br.branch_name, s.space_name
        """, {"start": start, "end": end})
    elif request.args:
        flash("Choose a future date, with the end time after the start time.", "error")
    members = query("SELECT member_id, full_name FROM members ORDER BY full_name")
    return render_template("book.html", spaces=spaces, members=members,
                           form=request.args, today=datetime.now().date())


@app.post("/book")
def create_booking():
    slot = read_slot(request.form)
    member_id = request.form.get("member_id", type=int)
    space_id = request.form.get("space_id", type=int)
    if not slot or not member_id or not space_id:
        flash("Choose a member, a space and a future time.", "error")
        return redirect(url_for("book"))

    params = {"member": member_id, "space": space_id, "start": slot[0], "end": slot[1]}
    try:
        with get_connection() as conn:
            conn.isolation_level = psycopg.IsolationLevel.SERIALIZABLE
            row = conn.execute("""
                INSERT INTO bookings (member_id, space_id, start_time, end_time)
                SELECT %(member)s, %(space)s, %(start)s, %(end)s
                WHERE NOT EXISTS (
                    SELECT 1 FROM bookings
                    WHERE space_id = %(space)s AND status <> 'cancelled'
                      AND start_time < %(end)s AND end_time > %(start)s)
                RETURNING booking_id
            """, params).fetchone()
            if row:
                log_action(conn, row["booking_id"], "booked")
    except psycopg.errors.SerializationFailure:
        row = None
    if not row:
        flash("Sorry, that space has just been taken. Check again.", "error")
        return redirect(url_for("book"))
    flash(f"Booking #{row['booking_id']} created. Record its payment below.", "ok")
    return redirect(url_for("payments"))


@app.route("/payments")
def payments():
    unpaid = query("""
        SELECT b.booking_id, m.full_name, s.space_name, b.start_time,
               ROUND(s.hourly_rate * EXTRACT(EPOCH FROM
                     (b.end_time - b.start_time)) / 3600, 2) AS due
        FROM bookings b
        JOIN members m ON m.member_id = b.member_id
        JOIN spaces s  ON s.space_id = b.space_id
        WHERE b.status <> 'cancelled'
          AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.booking_id = b.booking_id)
        ORDER BY b.start_time
    """)
    history = query("""
        SELECT v.payment_id, m.full_name, v.paid_for, v.amount, v.method, v.paid_at
        FROM payment_details v
        JOIN members m ON m.member_id = v.member_id
        ORDER BY v.paid_at DESC, v.payment_id DESC
    """)
    return render_template("payments.html", unpaid=unpaid, history=history)


@app.post("/payments/<int:booking_id>")
def pay(booking_id):
    method = request.form.get("method")
    if method not in ("card", "cash", "transfer"):
        flash("Choose a payment method.", "error")
        return redirect(url_for("payments"))
    try:
        with get_connection() as conn:
            conn.isolation_level = psycopg.IsolationLevel.SERIALIZABLE
            row = conn.execute("""
                INSERT INTO payments (booking_id, amount, method)
                SELECT b.booking_id,
                       ROUND(s.hourly_rate * EXTRACT(EPOCH FROM
                             (b.end_time - b.start_time)) / 3600, 2),
                       %(method)s
                FROM bookings b
                JOIN spaces s ON s.space_id = b.space_id
                WHERE b.booking_id = %(id)s AND b.status <> 'cancelled'
                  AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.booking_id = %(id)s)
                RETURNING amount
            """, {"id": booking_id, "method": method}).fetchone()
            if row:
                log_action(conn, booking_id, "paid")
    except psycopg.errors.SerializationFailure:
        row = None
    if row:
        flash(f"Payment of {row['amount']} recorded.", "ok")
    else:
        flash("That booking is already paid or cancelled.", "error")
    return redirect(url_for("payments"))


@app.route("/activity")
def activity():
    rows = query("""
        SELECT l.logged_at, l.action, l.booking_id, m.full_name, s.space_name
        FROM activity_log l
        JOIN bookings b ON b.booking_id = l.booking_id
        JOIN members m  ON m.member_id = b.member_id
        JOIN spaces s   ON s.space_id = b.space_id
        ORDER BY l.log_id DESC LIMIT 100
    """)
    return render_template("activity.html", rows=rows)


if __name__ == "__main__":
    app.run()
