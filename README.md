# Database-Project-Coworking-Space-Management-System
Coworking Space Management System
A PostgreSQL database that tracks members, membership plans, spaces in two branches, bookings and payments. It has 10 tables, 1 view and 21 queries, and is run from SQL Shell (psql). The data is stored as related tables: each row has a primary key, and foreign keys link the rows.

## ER diagram

![ER diagram](Screenshots/er_diagram.png)

| Table | Holds |
| --- | --- |
| `branches` | Coworking locations |
| `members` | Customers |
| `membership_plans` | Plans and monthly fees |
| `subscriptions` | Which member is on which plan |
| `spaces` | Desks, meeting rooms, private offices |
| `amenities` | Equipment |
| `space_amenities` | Equipment in each space (many-to-many) |
| `bookings` | Space reservations |
| `payments` | Payments for a subscription or a booking |

## Normalization

- **1NF:** each cell holds one value; amenity lists became rows in `space_amenities`.
- **2NF:** `amenity_name` depends only on `amenity_id`, so it is kept in `amenities`.
- **3NF:** city is stored in `branches` and plan fee in `membership_plans`; `payments` has no `member_id`, as it follows from the booking or subscription.

## Files

| File | Contents |
| --- | --- |
| `Activity_Log.sql` | Activity, logs |
| `Create_Tables.sql` | Database, tables, constraints |
| `Data.sql` | Inserts, CSV import, updates, deletes |
| `Useful_Queries.sql` | Basic and advanced queries, CSV export |
| `Useful_Transactions.sql` | Transactions and ACID |
| `Indexes.sql` | Indexes and speed test |
| `Backup_and_Restore.txt` | Backup and restore commands |
| `members.csv` | Sample data for import |

## Backup and restore

Run in Command Prompt, with the PostgreSQL `bin` folder on your `PATH`:

```
pg_dump -U postgres -F c -f coworking.backup coworking
createdb -U postgres coworking_restore
pg_restore -U postgres -d coworking_restore coworking.backup
```

## Website

A Flask app to check availability, book, cancel, record payments and view an activity log.

First run the database scripts above (`Useful_Queryies` creates a view the site needs). Then, in SQL Shell:

```
\c coworking
\i Activity_Log
```

Then in Command Prompt, from the repository folder:

```
cd Website
py -m venv venv
venv\Scripts\activate
pip install flask "psycopg[binary]"
python app.py
```

Enter your PostgreSQL password and open http://127.0.0.1:5000

For installed PY and Flask run:

cd C:\coworking_site
venv\Scripts\activate
python app.py
