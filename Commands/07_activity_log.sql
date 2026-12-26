-- 07_activity_log.sql : run once in SQL Shell, connected to coworking
-- The member and space are found through the booking, so they are not repeated here (3NF).
CREATE TABLE IF NOT EXISTS activity_log (
    log_id     SERIAL PRIMARY KEY,
    booking_id INTEGER     NOT NULL REFERENCES bookings(booking_id),
    action     VARCHAR(10) NOT NULL CHECK (action IN ('booked', 'cancelled', 'paid')),
    logged_at  TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);
