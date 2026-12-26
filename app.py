from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

import os
import mysql.connector
import requests
import re
import html
import csv
import io
from flask import Response
from datetime import date


# ==========================================================
# LOAD ENVIRONMENT VARIABLES
# ==========================================================

load_dotenv()


# ==========================================================
# FLASK APPLICATION
# ==========================================================

app = Flask(__name__)

# Set FLASK_SECRET_KEY in your local .env file. The random fallback is for
# development only; sessions will reset when the application restarts.
_secret_key = os.getenv("FLASK_SECRET_KEY")
if not _secret_key:
    import secrets
    _secret_key = secrets.token_hex(32)
    app.logger.warning(
        "FLASK_SECRET_KEY is not set. A temporary development key is being used."
    )
app.secret_key = _secret_key


# ==========================================================
# LOGIN REQUIRED
# ==========================================================

def login_required():
    return "logged_in" in session


# ==========================================================
# MySQL CONNECTION
# ==========================================================

def get_db_connection():
    """
    Open a MySQL connection over TCP.

    On Windows, MYSQL_HOST="." can make mysql-connector try the named pipe
    called "MySQL", causing error 2017 when that pipe is unavailable. Use
    127.0.0.1 for a local MySQL server to force a TCP connection.
    """
    host = (os.getenv("MYSQL_HOST") or "127.0.0.1").strip()
    if host in {"", ".", "localhost"}:
        host = "127.0.0.1"

    user = (os.getenv("MYSQL_USER") or "root").strip()
    password = os.getenv("MYSQL_PASSWORD", "")
    database = (os.getenv("MYSQL_DATABASE") or "").strip()

    try:
        port = int(os.getenv("MYSQL_PORT", "3306"))
    except ValueError as exc:
        raise RuntimeError("MYSQL_PORT must be a valid port number.") from exc

    if not database:
        raise RuntimeError(
            "MYSQL_DATABASE is not configured. Add your database name to the .env file."
        )

    return mysql.connector.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        connection_timeout=10,
        use_pure=True
    )


# ==========================================================
# LIVE CHICKEN RATE
# ==========================================================

def get_live_chicken_rate():

    url = "https://www.poultrykarnataka.net/"

    try:

        response = requests.get(
            url,
            timeout=15,
            headers={
                "User-Agent":
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/140.0 Safari/537.36"
            }
        )

        response.raise_for_status()

        text = response.text

        # Remove HTML tags
        text = re.sub(r"<[^>]+>", " ", text)

        # Decode HTML characters
        text = html.unescape(text)

        # Remove extra spaces
        text = re.sub(r"\s+", " ", text).strip()

        # Find Bangalore chicken rate
        match = re.search(
            r"Bangalore\s*:\s*(?:₹|Rs\.?|INR)?\s*\.?\s*(\d+(?:\.\d+)?)",
            text,
            re.IGNORECASE
        )

        if match:

            rate = float(match.group(1))

            print(
                "LIVE BANGALORE CHICKEN RATE:",
                rate
            )

            if rate.is_integer():
                return int(rate)

            return rate

        print("Bangalore rate was not found.")

        position = text.lower().find("bangalore")

        if position != -1:

            print(
                "KPFBA TEXT:",
                text[position:position + 200]
            )

        return None

    except Exception as e:

        print(
            "Unable to fetch live chicken rate:",
            e
        )

        return None


# ==========================================================
# DASHBOARD
# ==========================================================

@app.route("/")
def home():
    if not login_required():
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT *
            FROM daily_records
            ORDER BY date DESC, id DESC
            LIMIT 1
        """)
        latest_record = cursor.fetchone()

        cursor.execute("""
            SELECT
                COALESCE(SUM(mortality), 0) AS total_mortality,
                COALESCE(SUM(eggs), 0) AS total_eggs,
                COALESCE(SUM(feed), 0) AS total_feed
            FROM daily_records
        """)
        totals = cursor.fetchone()

        cursor.execute("""
            SELECT COALESCE(SUM(amount), 0) AS total_expenses
            FROM expenses
        """)
        expense_total = cursor.fetchone()

        cursor.execute("""
            SELECT COALESCE(SUM(total_amount), 0) AS total_income
            FROM income
        """)
        income_total = cursor.fetchone()

        total_expenses = float(expense_total["total_expenses"] or 0)
        total_income = float(income_total["total_income"] or 0)
        net_profit = total_income - total_expenses

        cursor.execute("""
            SELECT *
            FROM daily_records
            ORDER BY date DESC, id DESC
            LIMIT 5
        """)
        recent_records = cursor.fetchall()

        cursor.execute("""
            SELECT
                id, chicken_name, breed, age, quantity, mortality,
                GREATEST(quantity - mortality, 0) AS live_quantity,
                status
            FROM chickens
            ORDER BY id DESC
        """)
        chicken_batches = cursor.fetchall()

        cursor.execute("""
            SELECT
                COALESCE(SUM(quantity), 0) AS total_chickens,
                COALESCE(SUM(mortality), 0) AS total_mortality,
                COALESCE(SUM(GREATEST(quantity - mortality, 0)), 0)
                    AS total_live_chickens
            FROM chickens
        """)
        chicken_summary = cursor.fetchone()

        total_chickens = int(chicken_summary["total_chickens"] or 0)
        total_mortality = int(chicken_summary["total_mortality"] or 0)
        total_live_chickens = int(chicken_summary["total_live_chickens"] or 0)
        live_chickens = int(latest_record["live_chickens"] or 0) if latest_record else 0

    finally:
        cursor.close()
        connection.close()

    live_chicken_rate = get_live_chicken_rate()

    return render_template(
        "index.html",
        chicken_batches=chicken_batches,
        total_chickens=total_chickens,
        total_mortality=total_mortality,
        total_live_chickens=total_live_chickens,
        live_chickens=live_chickens,
        daily_total_mortality=int(totals["total_mortality"] or 0),
        total_eggs=int(totals["total_eggs"] or 0),
        total_feed=float(totals["total_feed"] or 0),
        records=recent_records,
        live_chicken_rate=live_chicken_rate,
        total_income=total_income,
        total_expenses=total_expenses,
        net_profit=net_profit
    )


# ==========================================================
# LOGIN
# ==========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )

        if not username or not password:
            return "Username and password are required"

        connection = get_db_connection()

        cursor = connection.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT *
            FROM users
            WHERE username = %s
            AND is_active = TRUE
        """, (username,))

        user = cursor.fetchone()

        cursor.close()
        connection.close()

        if user and user["password_hash"]:

            if check_password_hash(
                user["password_hash"],
                password
            ):

                session.clear()
                session["logged_in"] = True
                session["username"] = user["username"]

                return redirect(
                    url_for("home")
                )

        return "Invalid username or password"

    return render_template(
        "login.html"
    )


# ==========================================================
# FORGOT PASSWORD
# ==========================================================

@app.route(
    "/forgot-password",
    methods=["GET", "POST"]
)
def forgot_password():

    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        if not username:
            return "Username is required"

        connection = get_db_connection()

        cursor = connection.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT id, username, phone
            FROM users
            WHERE username = %s
            AND is_active = TRUE
        """, (username,))

        user = cursor.fetchone()

        cursor.close()
        connection.close()

        if not user:
            return "User not found"

        return render_template(
            "reset_password.html",
            user=user
        )

    return render_template(
        "forgot_password.html"
    )


# ==========================================================
# RESET PASSWORD
# ==========================================================

@app.route(
    "/reset-password",
    methods=["POST"]
)
def reset_password():

    user_id = request.form.get(
        "user_id",
        ""
    ).strip()

    password = request.form.get(
        "password",
        ""
    )

    confirm_password = request.form.get(
        "confirm_password",
        ""
    )

    if (
        not user_id
        or not password
        or not confirm_password
    ):
        return "All fields are required"

    if password != confirm_password:
        return "Passwords do not match"

    if len(password) < 6:
        return "Password must be at least 6 characters"

    password_hash = generate_password_hash(
        password
    )

    connection = get_db_connection()

    cursor = connection.cursor()

    cursor.execute("""
        UPDATE users
        SET password_hash = %s
        WHERE id = %s
        AND is_active = TRUE
    """, (
        password_hash,
        user_id
    ))

    connection.commit()

    cursor.close()
    connection.close()

    return redirect(
        url_for("login")
    )


# ==========================================================
# LOGOUT
# ==========================================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(
        url_for("login")
    )


# ==========================================================
# DAILY FARM ENTRY
# ==========================================================

@app.route(
    "/daily-entry",
    methods=["GET", "POST"]
)
def daily_entry():
    if not login_required():
        return redirect(url_for("login"))

    record = None
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id, chicken_name, quantity, mortality
            FROM chickens
            ORDER BY chicken_name
        """)
        chicken_batches_for_form = cursor.fetchall()

        if request.method == "POST":
            date = request.form.get("date", "").strip()
            chicken_id_text = request.form.get("chicken_id", "").strip()
            total_chickens_text = request.form.get("total_chickens", "").strip()
            mortality_text = request.form.get("mortality", "").strip()
            feed_text = request.form.get("feed", "").strip()
            eggs_text = request.form.get("eggs", "").strip()

            if not all([date, mortality_text, feed_text, eggs_text]):
                return "Date, mortality, feed and eggs are required", 400

            try:
                mortality = int(mortality_text)
                feed = float(feed_text)
                eggs = int(eggs_text)
                total_chickens_input = int(total_chickens_text) if total_chickens_text else None
            except ValueError:
                return "Please enter valid numeric values", 400

            if mortality < 0 or feed < 0 or eggs < 0:
                return "Mortality, feed and eggs cannot be negative", 400

            chicken_id = None
            if chicken_id_text:
                try:
                    chicken_id = int(chicken_id_text)
                except ValueError:
                    return "Please select a valid chicken batch", 400

                cursor.execute("""
                    SELECT id, chicken_name, quantity, mortality
                    FROM chickens
                    WHERE id = %s
                    FOR UPDATE
                """, (chicken_id,))
                batch = cursor.fetchone()

                if batch is None:
                    return "Chicken batch not found", 404

                current_mortality = int(batch["mortality"] or 0)
                current_live = int(batch["quantity"]) - current_mortality
                if mortality > current_live:
                    return "Daily mortality cannot exceed live chickens in this batch", 400

                new_cumulative_mortality = current_mortality + mortality
                total_chickens = int(batch["quantity"])
                live_chickens = total_chickens - new_cumulative_mortality

                cursor.execute("""
                    UPDATE chickens
                    SET mortality = %s
                    WHERE id = %s
                """, (new_cumulative_mortality, chicken_id))
            else:
                # Compatibility with the existing form until its batch selector is added.
                if total_chickens_input is None:
                    return "Select a chicken batch. Update daily_entry.html with a chicken_id selector.", 400
                total_chickens = total_chickens_input
                if total_chickens < 0 or mortality > total_chickens:
                    return "Mortality must be between zero and total chickens", 400
                live_chickens = total_chickens - mortality

            cursor.execute("""
                INSERT INTO daily_records
                    (date, total_chickens, mortality, live_chickens, feed, eggs, chicken_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                date, total_chickens, mortality, live_chickens,
                feed, eggs, chicken_id
            ))
            connection.commit()

            record = {
                "date": date,
                "total_chickens": total_chickens,
                "mortality": mortality,
                "live_chickens": live_chickens,
                "feed": feed,
                "eggs": eggs
            }
    finally:
        cursor.close()
        connection.close()

    return render_template(
        "daily_entry.html",
        record=record,
        chicken_batches=chicken_batches_for_form
    )


# ==========================================================
# FARM RECORDS
# ==========================================================

@app.route("/records")
def records():

    if not login_required():
        return redirect(url_for("login"))

    search = request.args.get(
        "search",
        ""
    ).strip()

    from_date = request.args.get(
        "from_date",
        ""
    ).strip()

    to_date = request.args.get(
        "to_date",
        ""
    ).strip()

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    query = """
        SELECT *
        FROM daily_records
        WHERE 1=1
    """

    params = []

    if search:

        query += """
            AND (
                DATE_FORMAT(date, '%Y-%m-%d') LIKE %s
                OR CAST(total_chickens AS CHAR) LIKE %s
                OR CAST(mortality AS CHAR) LIKE %s
                OR CAST(live_chickens AS CHAR) LIKE %s
                OR CAST(eggs AS CHAR) LIKE %s
            )
        """

        search_value = f"%{search}%"

        params.extend([
            search_value,
            search_value,
            search_value,
            search_value,
            search_value
        ])

    if from_date:

        query += " AND date >= %s"

        params.append(from_date)

    if to_date:

        query += " AND date <= %s"

        params.append(to_date)

    query += """
        ORDER BY date DESC, id DESC
    """

    cursor.execute(
        query,
        params
    )

    records = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "records.html",
        records=records,
        search=search,
        from_date=from_date,
        to_date=to_date
    )


# ==========================================================
# EDIT FARM RECORD
# ==========================================================

@app.route(
    "/records/edit/<int:id>",
    methods=["GET", "POST"]
)
def edit_record(id):

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    if request.method == "POST":

        date = request.form.get(
            "date",
            ""
        ).strip()

        total_chickens = request.form.get(
            "total_chickens",
            ""
        ).strip()

        mortality = request.form.get(
            "mortality",
            ""
        ).strip()

        feed = request.form.get(
            "feed",
            ""
        ).strip()

        eggs = request.form.get(
            "eggs",
            ""
        ).strip()

        if not all([
            date,
            total_chickens,
            mortality,
            feed,
            eggs
        ]):

            cursor.close()
            connection.close()

            return "All fields are required"

        try:

            total_chickens = int(
                total_chickens
            )

            mortality = int(
                mortality
            )

            feed = float(
                feed
            )

            eggs = int(
                eggs
            )

        except ValueError:

            cursor.close()
            connection.close()

            return "Please enter valid numbers"

        if total_chickens < 0:

            cursor.close()
            connection.close()

            return "Total chickens cannot be negative"

        if mortality < 0:

            cursor.close()
            connection.close()

            return "Mortality cannot be negative"

        if mortality > total_chickens:

            cursor.close()
            connection.close()

            return "Mortality cannot be greater than total chickens"

        if feed < 0:

            cursor.close()
            connection.close()

            return "Feed cannot be negative"

        if eggs < 0:

            cursor.close()
            connection.close()

            return "Eggs cannot be negative"

        live_chickens = (
            total_chickens - mortality
        )

        cursor.execute("""
            UPDATE daily_records
            SET
                date = %s,
                total_chickens = %s,
                mortality = %s,
                live_chickens = %s,
                feed = %s,
                eggs = %s
            WHERE id = %s
        """, (
            date,
            total_chickens,
            mortality,
            live_chickens,
            feed,
            eggs,
            id
        ))

        connection.commit()

        cursor.close()
        connection.close()

        return redirect(
            url_for("records")
        )

    cursor.execute("""
        SELECT *
        FROM daily_records
        WHERE id = %s
    """, (id,))

    record = cursor.fetchone()

    cursor.close()
    connection.close()

    if record is None:
        return "Record not found", 404

    return render_template(
        "edit_record.html",
        record=record
    )


# ==========================================================
# DELETE FARM RECORD
# ==========================================================

@app.route(
    "/records/delete/<int:id>"
)
def delete_record(id):

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM daily_records
        WHERE id = %s
    """, (id,))

    connection.commit()

    cursor.close()
    connection.close()

    return redirect(
        url_for("records")
    )


# ==========================================================
# CHICKENS MANAGEMENT
# ==========================================================

@app.route("/chickens")
def chickens():

    if not login_required():
        return redirect(
            url_for("login")
        )

    search = request.args.get(
        "search",
        ""
    ).strip()

    status = request.args.get(
        "status",
        ""
    ).strip()

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    query = """
        SELECT *
        FROM chickens
        WHERE 1=1
    """

    params = []

    if search:

        query += """
            AND (
                chicken_name LIKE %s
                OR breed LIKE %s
                OR CAST(age AS CHAR) LIKE %s
                OR CAST(quantity AS CHAR) LIKE %s
            )
        """

        search_value = f"%{search}%"

        params.extend([
            search_value,
            search_value,
            search_value,
            search_value
        ])

    if status:

        query += """
            AND status = %s
        """

        params.append(status)

    query += """
        ORDER BY id DESC
    """

    cursor.execute(
        query,
        params
    )

    chickens = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "chickens.html",
        chickens=chickens,
        search=search,
        status=status
    )
# ==========================================================
# UPDATE BATCH MORTALITY
# ==========================================================

@app.route("/chickens/mortality/<int:id>", methods=["POST"])
def update_chicken_mortality(id):

    if not login_required():
        return redirect(url_for("login"))

    mortality_text = request.form.get("mortality", "").strip()

    try:
        mortality = int(mortality_text)
    except ValueError:
        return "Mortality must be a valid whole number", 400

    if mortality < 0:
        return "Mortality cannot be negative", 400

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT quantity FROM chickens WHERE id = %s",
            (id,)
        )
        chicken = cursor.fetchone()

        if chicken is None:
            return "Chicken batch not found", 404

        if mortality > chicken["quantity"]:
            return "Mortality cannot exceed batch quantity", 400

        cursor.execute(
            "UPDATE chickens SET mortality = %s WHERE id = %s",
            (mortality, id)
        )
        connection.commit()

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("chickens"))


# ==========================================================
# ADD CHICKEN
# ==========================================================

@app.route(
    "/chickens/add",
    methods=["GET", "POST"]
)
def add_chicken():

    if not login_required():
        return redirect(
            url_for("login")
        )

    if request.method == "POST":

        chicken_name = request.form.get(
            "chicken_name",
            ""
        ).strip()

        breed = request.form.get(
            "breed",
            ""
        ).strip()

        age_text = request.form.get(
            "age",
            ""
        ).strip()

        quantity_text = request.form.get(
            "quantity",
            ""
        ).strip()

        status = request.form.get(
            "status",
            ""
        ).strip()

        if not all([
            chicken_name,
            breed,
            age_text,
            quantity_text,
            status
        ]):

            return "All fields are required"

        try:

            age = int(age_text)

            quantity = int(
                quantity_text
            )

        except ValueError:

            return "Age and quantity must be valid numbers"

        if age < 0:
            return "Age cannot be negative"

        if quantity < 0:
            return "Quantity cannot be negative"

        allowed_statuses = [
            "Active",
            "Inactive",
            "Sold"
        ]

        if status not in allowed_statuses:
            return "Invalid chicken status"

        connection = get_db_connection()

        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO chickens
            (
                chicken_name,
                breed,
                age,
                quantity,
                status
            )
            VALUES (%s, %s, %s, %s, %s)
        """, (
            chicken_name,
            breed,
            age,
            quantity,
            status
        ))

        connection.commit()

        cursor.close()
        connection.close()

        return redirect(
            url_for("chickens")
        )

    return render_template(
        "edit_chicken.html",
        chicken=None
    )


# ==========================================================
# EDIT CHICKEN
# ==========================================================

@app.route(
    "/chickens/edit/<int:id>",
    methods=["GET", "POST"]
)
def edit_chicken(id):

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    if request.method == "POST":

        chicken_name = request.form.get(
            "chicken_name",
            ""
        ).strip()

        breed = request.form.get(
            "breed",
            ""
        ).strip()

        age_text = request.form.get(
            "age",
            ""
        ).strip()

        quantity_text = request.form.get(
            "quantity",
            ""
        ).strip()

        status = request.form.get(
            "status",
            ""
        ).strip()

        if not all([
            chicken_name,
            breed,
            age_text,
            quantity_text,
            status
        ]):

            cursor.close()
            connection.close()

            return "All fields are required"

        try:

            age = int(age_text)

            quantity = int(
                quantity_text
            )

        except ValueError:

            cursor.close()
            connection.close()

            return "Age and quantity must be valid numbers"

        if age < 0:

            cursor.close()
            connection.close()

            return "Age cannot be negative"

        if quantity < 0:

            cursor.close()
            connection.close()

            return "Quantity cannot be negative"

        allowed_statuses = [
            "Active",
            "Inactive",
            "Sold"
        ]

        if status not in allowed_statuses:

            cursor.close()
            connection.close()

            return "Invalid chicken status"

        cursor.execute("""
            UPDATE chickens
            SET
                chicken_name = %s,
                breed = %s,
                age = %s,
                quantity = %s,
                status = %s
            WHERE id = %s
        """, (
            chicken_name,
            breed,
            age,
            quantity,
            status,
            id
        ))

        connection.commit()

        cursor.close()
        connection.close()

        return redirect(
            url_for("chickens")
        )

    cursor.execute("""
        SELECT *
        FROM chickens
        WHERE id = %s
    """, (id,))

    chicken = cursor.fetchone()

    cursor.close()
    connection.close()

    if chicken is None:
        return "Chicken record not found", 404

    return render_template(
        "edit_chicken.html",
        chicken=chicken
    )


# ==========================================================
# DELETE CHICKEN
# ==========================================================

@app.route(
    "/chickens/delete/<int:id>"
)
def delete_chicken(id):

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM chickens
        WHERE id = %s
    """, (id,))

    connection.commit()

    cursor.close()
    connection.close()

    return redirect(
        url_for("chickens")
    )


# ==========================================================
# ANALYTICS
# ==========================================================

@app.route("/analytics")
def analytics():

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    # Get all daily records

    cursor.execute("""
        SELECT
            date,
            total_chickens,
            mortality,
            live_chickens,
            feed,
            eggs
        FROM daily_records
        ORDER BY date ASC, id ASC
    """)

    records = cursor.fetchall()

    # Latest farm information

    cursor.execute("""
        SELECT
            total_chickens,
            live_chickens,
            mortality,
            feed,
            eggs
        FROM daily_records
        ORDER BY date DESC, id DESC
        LIMIT 1
    """)

    latest = cursor.fetchone()

    cursor.close()
    connection.close()

    # Default values

    if latest:

        total_chickens = latest[
            "total_chickens"
        ]

        live_chickens = latest[
            "live_chickens"
        ]

        mortality = latest[
            "mortality"
        ]

        feed = latest[
            "feed"
        ]

        eggs = latest[
            "eggs"
        ]

    else:

        total_chickens = 0
        live_chickens = 0
        mortality = 0
        feed = 0
        eggs = 0

    # Chart data

    dates = [
        str(record["date"])
        for record in records
    ]

    total_chickens_data = [
        record["total_chickens"]
        for record in records
    ]

    live_chickens_data = [
        record["live_chickens"]
        for record in records
    ]

    mortality_data = [
        record["mortality"]
        for record in records
    ]

    eggs_data = [
        record["eggs"]
        for record in records
    ]

    feed_data = [
        float(record["feed"])
        for record in records
    ]

    return render_template(
        "analytics.html",
        records=records,
        total_chickens=total_chickens,
        live_chickens=live_chickens,
        mortality=mortality,
        feed=feed,
        eggs=eggs,
        dates=dates,
        total_chickens_data=total_chickens_data,
        live_chickens_data=live_chickens_data,
        mortality_data=mortality_data,
        eggs_data=eggs_data,
        feed_data=feed_data
    )


# ==========================================================
# EXPENSES
# ==========================================================

@app.route("/expenses")
def expenses():

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute("""
        SELECT *
        FROM expenses
        ORDER BY date DESC, id DESC
    """)

    expenses = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "expenses.html",
        expenses=expenses
    )


# ==========================================================
# ADD EXPENSE
# ==========================================================

@app.route(
    "/expenses/add",
    methods=["GET", "POST"]
)
def add_expense():

    if not login_required():
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":
            expense_date = request.form.get("date", "").strip()
            category = request.form.get("category", "").strip()
            description = request.form.get("description", "").strip()
            amount_text = request.form.get("amount", "").strip()
            chicken_id_text = request.form.get("chicken_id", "").strip()

            if not all([expense_date, category, amount_text]):
                return "Date, category and amount are required", 400

            try:
                amount = float(amount_text)
                chicken_id = int(chicken_id_text) if chicken_id_text else None
            except ValueError:
                return "Amount or batch selection is invalid", 400

            if amount <= 0:
                return "Amount must be greater than zero", 400

            if chicken_id is not None:
                cursor.execute("SELECT id FROM chickens WHERE id = %s", (chicken_id,))
                if not cursor.fetchone():
                    return "Selected batch was not found", 400

            cursor.execute("""
                INSERT INTO expenses (date, category, description, amount, chicken_id)
                VALUES (%s, %s, %s, %s, %s)
            """, (expense_date, category, description, amount, chicken_id))
            connection.commit()
            return redirect(url_for("expenses"))

        cursor.execute("SELECT id, chicken_name FROM chickens ORDER BY id")
        chickens = cursor.fetchall()
        return render_template("expense_form.html", chickens=chickens)

    except Exception:
        connection.rollback()
        app.logger.exception("Error adding expense")
        raise
    finally:
        cursor.close()
        connection.close()


# ==========================================================
# DELETE EXPENSE
# ==========================================================

@app.route(
    "/expenses/delete/<int:id>"
)
def delete_expense(id):

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM expenses
        WHERE id = %s
    """, (id,))

    connection.commit()

    cursor.close()
    connection.close()

    return redirect(
        url_for("expenses")
    )


# ==========================================================
# INCOME
# ==========================================================

@app.route("/income")
def income():

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute("""
        SELECT *
        FROM income
        ORDER BY date DESC, id DESC
    """)

    income_records = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "income.html",
        income_records=income_records
    )


# ==========================================================
# ADD INCOME
# ==========================================================

@app.route(
    "/income/add",
    methods=["GET", "POST"]
)
def add_income():

    if not login_required():
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":
            income_date = request.form.get("date", "").strip()
            source = request.form.get("source", "").strip()
            description = request.form.get("description", "").strip()
            quantity_text = request.form.get("quantity", "").strip()
            rate_text = request.form.get("rate", "").strip()
            chicken_id_text = request.form.get("chicken_id", "").strip()

            if not all([income_date, source, quantity_text, rate_text]):
                return "Date, source, quantity and rate are required", 400

            try:
                quantity = float(quantity_text)
                rate = float(rate_text)
                chicken_id = int(chicken_id_text) if chicken_id_text else None
            except ValueError:
                return "Quantity, rate or batch selection is invalid", 400

            if quantity <= 0 or rate <= 0:
                return "Quantity and rate must be greater than zero", 400

            if chicken_id is not None:
                cursor.execute("SELECT id FROM chickens WHERE id = %s", (chicken_id,))
                if not cursor.fetchone():
                    return "Selected batch was not found", 400

            total_amount = round(quantity * rate, 2)

            cursor.execute("""
                INSERT INTO income
                    (date, source, description, quantity, rate, total_amount, chicken_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                income_date, source, description,
                quantity, rate, total_amount, chicken_id
            ))
            connection.commit()
            return redirect(url_for("income"))

        cursor.execute("SELECT id, chicken_name FROM chickens ORDER BY id")
        chickens = cursor.fetchall()
        return render_template("income_form.html", chickens=chickens)

    except Exception:
        connection.rollback()
        app.logger.exception("Error adding income")
        raise
    finally:
        cursor.close()
        connection.close()


# ==========================================================
# DELETE INCOME
# ==========================================================

@app.route(
    "/income/delete/<int:id>"
)
def delete_income(id):

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM income
        WHERE id = %s
    """, (id,))

    connection.commit()

    cursor.close()
    connection.close()

    return redirect(
        url_for("income")
    )


# ==========================================================
# PROFIT & LOSS
# ==========================================================

@app.route("/profit-loss")
def profit_loss():
    """Monthly farm-wide and batch-wise profit/loss report."""
    if not login_required():
        return redirect(url_for("login"))

    selected_month = request.args.get("month", date.today().strftime("%Y-%m")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", selected_month):
        selected_month = date.today().strftime("%Y-%m")

    try:
        year, month_number = map(int, selected_month.split("-"))
        month_start = date(year, month_number, 1)
        if month_number == 12:
            next_month_start = date(year + 1, 1, 1)
        else:
            next_month_start = date(year, month_number + 1, 1)
    except ValueError:
        selected_month = date.today().strftime("%Y-%m")
        year, month_number = map(int, selected_month.split("-"))
        month_start = date(year, month_number, 1)
        next_month_start = date(year + 1, 1, 1) if month_number == 12 else date(year, month_number + 1, 1)

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT COALESCE(SUM(total_amount), 0) AS total_income
            FROM income WHERE date >= %s AND date < %s
        """, (month_start, next_month_start))
        total_income = float((cursor.fetchone() or {}).get("total_income") or 0)

        cursor.execute("""
            SELECT COALESCE(SUM(amount), 0) AS total_expenses
            FROM expenses WHERE date >= %s AND date < %s
        """, (month_start, next_month_start))
        total_expenses = float((cursor.fetchone() or {}).get("total_expenses") or 0)

        net_profit = total_income - total_expenses
        profit_margin = (net_profit / total_income * 100) if total_income else 0

        cursor.execute("""
            SELECT c.id AS chicken_id, c.chicken_name,
                   COALESCE(i.batch_income, 0) AS batch_income,
                   COALESCE(e.batch_expenses, 0) AS batch_expenses
            FROM chickens c
            LEFT JOIN (
                SELECT chicken_id, SUM(total_amount) AS batch_income
                FROM income
                WHERE date >= %s AND date < %s AND chicken_id IS NOT NULL
                GROUP BY chicken_id
            ) i ON i.chicken_id = c.id
            LEFT JOIN (
                SELECT chicken_id, SUM(amount) AS batch_expenses
                FROM expenses
                WHERE date >= %s AND date < %s AND chicken_id IS NOT NULL
                GROUP BY chicken_id
            ) e ON e.chicken_id = c.id
            ORDER BY c.id
        """, (month_start, next_month_start, month_start, next_month_start))
        batch_profit_loss = cursor.fetchall()

        for batch in batch_profit_loss:
            batch["batch_income"] = float(batch.get("batch_income") or 0)
            batch["batch_expenses"] = float(batch.get("batch_expenses") or 0)
            batch["net_profit"] = batch["batch_income"] - batch["batch_expenses"]
            batch["profit_margin"] = (
                batch["net_profit"] / batch["batch_income"] * 100
                if batch["batch_income"] else 0
            )

        cursor.execute("""
            SELECT COALESCE(SUM(total_amount), 0) AS unassigned_income
            FROM income
            WHERE date >= %s AND date < %s AND chicken_id IS NULL
        """, (month_start, next_month_start))
        unassigned_income = float((cursor.fetchone() or {}).get("unassigned_income") or 0)

        cursor.execute("""
            SELECT COALESCE(SUM(amount), 0) AS unassigned_expenses
            FROM expenses
            WHERE date >= %s AND date < %s AND chicken_id IS NULL
        """, (month_start, next_month_start))
        unassigned_expenses = float((cursor.fetchone() or {}).get("unassigned_expenses") or 0)

        cursor.execute("""
            SELECT source, COALESCE(SUM(total_amount), 0) AS amount
            FROM income
            WHERE date >= %s AND date < %s
            GROUP BY source ORDER BY amount DESC
        """, (month_start, next_month_start))
        income_by_source = cursor.fetchall()
        for item in income_by_source:
            item["amount"] = float(item.get("amount") or 0)

        cursor.execute("""
            SELECT category, COALESCE(SUM(amount), 0) AS amount
            FROM expenses
            WHERE date >= %s AND date < %s
            GROUP BY category ORDER BY amount DESC
        """, (month_start, next_month_start))
        expenses_by_category = cursor.fetchall()
        for item in expenses_by_category:
            item["amount"] = float(item.get("amount") or 0)

        cursor.execute("""
            SELECT DATE_FORMAT(month_date, '%Y-%m') AS month,
                   month_income, month_expenses,
                   month_income - month_expenses AS net_profit
            FROM (
                SELECT all_months.month_date,
                       COALESCE(i.amount, 0) AS month_income,
                       COALESCE(e.amount, 0) AS month_expenses
                FROM (
                    SELECT DISTINCT DATE_FORMAT(date, '%Y-%m-01') AS month_date FROM income
                    UNION
                    SELECT DISTINCT DATE_FORMAT(date, '%Y-%m-01') AS month_date FROM expenses
                ) all_months
                LEFT JOIN (
                    SELECT DATE_FORMAT(date, '%Y-%m-01') AS month_date,
                           SUM(total_amount) AS amount
                    FROM income GROUP BY DATE_FORMAT(date, '%Y-%m-01')
                ) i ON i.month_date = all_months.month_date
                LEFT JOIN (
                    SELECT DATE_FORMAT(date, '%Y-%m-01') AS month_date,
                           SUM(amount) AS amount
                    FROM expenses GROUP BY DATE_FORMAT(date, '%Y-%m-01')
                ) e ON e.month_date = all_months.month_date
            ) monthly_summary
            ORDER BY month_date DESC LIMIT 12
        """)
        monthly_financials = cursor.fetchall()
        monthly_financials.reverse()
        for item in monthly_financials:
            item["month_income"] = float(item.get("month_income") or 0)
            item["month_expenses"] = float(item.get("month_expenses") or 0)
            item["net_profit"] = float(item.get("net_profit") or 0)

        return render_template(
            "profit_loss.html",
            selected_month=selected_month,
            total_income=total_income,
            total_expenses=total_expenses,
            net_profit=net_profit,
            profit_margin=profit_margin,
            batch_profit_loss=batch_profit_loss,
            unassigned_income=unassigned_income,
            unassigned_expenses=unassigned_expenses,
            income_by_source=income_by_source,
            expenses_by_category=expenses_by_category,
            monthly_financials=monthly_financials,
        )

    finally:
        cursor.close()
        connection.close()



# ==========================================================
# MONTHLY RECORDS
# ==========================================================

@app.route("/monthly-records")
def monthly_records():
    if not login_required():
        return redirect(url_for("login"))

    from datetime import date

    # Accept only a valid YYYY-MM month value.
    selected_month = request.args.get("month", "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", selected_month):
        selected_month = date.today().strftime("%Y-%m")

    try:
        year, month_number = map(int, selected_month.split("-"))
        month_start = date(year, month_number, 1)
        if month_number == 12:
            next_month_start = date(year + 1, 1, 1)
        else:
            next_month_start = date(year, month_number + 1, 1)
    except ValueError:
        selected_month = date.today().strftime("%Y-%m")
        year, month_number = map(int, selected_month.split("-"))
        month_start = date(year, month_number, 1)
        next_month_start = (
            date(year + 1, 1, 1)
            if month_number == 12
            else date(year, month_number + 1, 1)
        )

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        # Monthly activity totals. Mortality, feed, and eggs are daily
        # amounts, so summing them gives the monthly totals.
        cursor.execute("""
            SELECT
                COUNT(*) AS entry_count,
                COALESCE(SUM(mortality), 0) AS total_mortality,
                COALESCE(SUM(feed), 0) AS total_feed,
                COALESCE(SUM(eggs), 0) AS total_eggs
            FROM daily_records
            WHERE date >= %s AND date < %s
        """, (month_start, next_month_start))
        summary = cursor.fetchone()

        # Latest recorded flock count for the selected month (do not sum
        # daily flock counts, because that would double-count chickens).
        cursor.execute("""
            SELECT total_chickens, live_chickens
            FROM daily_records
            WHERE date >= %s AND date < %s
            ORDER BY date DESC, id DESC
            LIMIT 1
        """, (month_start, next_month_start))
        latest = cursor.fetchone()

        # Daily records, including the batch name when chicken_id is present.
        cursor.execute("""
            SELECT
                dr.id,
                dr.date,
                dr.total_chickens,
                dr.mortality,
                dr.live_chickens,
                dr.feed,
                dr.eggs,
                c.chicken_name
            FROM daily_records AS dr
            LEFT JOIN chickens AS c ON c.id = dr.chicken_id
            WHERE dr.date >= %s AND dr.date < %s
            ORDER BY dr.date DESC, dr.id DESC
        """, (month_start, next_month_start))
        monthly_entries = cursor.fetchall()

        cursor.execute("""
            SELECT COALESCE(SUM(total_amount), 0) AS total_income
            FROM income
            WHERE date >= %s AND date < %s
        """, (month_start, next_month_start))
        income_result = cursor.fetchone()

        cursor.execute("""
            SELECT COALESCE(SUM(amount), 0) AS total_expenses
            FROM expenses
            WHERE date >= %s AND date < %s
        """, (month_start, next_month_start))
        expense_result = cursor.fetchone()

    finally:
        cursor.close()
        connection.close()

    total_income = float((income_result or {}).get("total_income") or 0)
    total_expenses = float((expense_result or {}).get("total_expenses") or 0)

    return render_template(
        "monthly_records.html",
        selected_month=selected_month,
        summary=summary or {
            "entry_count": 0,
            "total_mortality": 0,
            "total_feed": 0,
            "total_eggs": 0,
        },
        latest=latest,
        monthly_entries=monthly_entries,
        # Aliases retained for templates that use the name `records`.
        records=monthly_entries,
        total_income=total_income,
        total_expenses=total_expenses,
        net_profit=total_income - total_expenses,
    )
@app.route("/monthly-records/download")
def download_monthly_records():
    if not login_required():
        return redirect(url_for("login"))

    selected_month = request.args.get("month", "")

    try:
        month_start = date.fromisoformat(selected_month + "-01")
    except ValueError:
        return "Invalid month. Please select a valid month.", 400

    if month_start.month == 12:
        next_month = date(month_start.year + 1, 1, 1)
    else:
        next_month = date(month_start.year, month_start.month + 1, 1)

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT date, total_chickens, mortality,
                   live_chickens, feed, eggs
            FROM daily_records
            WHERE date >= %s AND date < %s
            ORDER BY date ASC, id ASC
        """, (month_start, next_month))

        records = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Date",
        "Total Chickens",
        "Mortality",
        "Live Chickens",
        "Feed (kg)",
        "Eggs"
    ])

    for record in records:
        writer.writerow([
            record["date"],
            record["total_chickens"],
            record["mortality"],
            record["live_chickens"],
            record["feed"],
            record["eggs"]
        ])

    filename = f"poultry_monthly_report_{selected_month}.csv"

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )

# ==========================================================
# RUN APPLICATION
# ==========================================================

if __name__ == "__main__":
    debug_enabled = os.getenv("FLASK_DEBUG", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    app.run(debug=debug_enabled)