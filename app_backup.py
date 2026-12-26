from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

import os
import mysql.connector
import requests
import re
import html


# ==========================================================
# LOAD ENVIRONMENT VARIABLES
# ==========================================================

load_dotenv()


# ==========================================================
# FLASK APPLICATION
# ==========================================================

app = Flask(__name__)

app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "change-this-secret-key"
)


# ==========================================================
# LOGIN REQUIRED
# ==========================================================

def login_required():
    return "logged_in" in session


# ==========================================================
# MySQL CONNECTION
# ==========================================================

def get_db_connection():

    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST"),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DATABASE")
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
        return redirect(
            url_for("login")
        )

    if request.method == "POST":

        date = request.form.get(
            "date",
            ""
        ).strip()

        category = request.form.get(
            "category",
            ""
        ).strip()

        description = request.form.get(
            "description",
            ""
        ).strip()

        amount_text = request.form.get(
            "amount",
            ""
        ).strip()

        if not all([
            date,
            category,
            amount_text
        ]):

            return "Date, category and amount are required"

        try:

            amount = float(
                amount_text
            )

        except ValueError:

            return "Amount must be a valid number"

        if amount <= 0:

            return "Amount must be greater than zero"

        connection = get_db_connection()

        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO expenses
            (
                date,
                category,
                description,
                amount
            )
            VALUES (%s, %s, %s, %s)
        """, (
            date,
            category,
            description,
            amount
        ))

        connection.commit()

        cursor.close()
        connection.close()

        return redirect(
            url_for("expenses")
        )

    return render_template(
        "expense_form.html"
    )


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
        return redirect(
            url_for("login")
        )

    if request.method == "POST":

        date = request.form.get(
            "date",
            ""
        ).strip()

        source = request.form.get(
            "source",
            ""
        ).strip()

        description = request.form.get(
            "description",
            ""
        ).strip()

        quantity_text = request.form.get(
            "quantity",
            ""
        ).strip()

        rate_text = request.form.get(
            "rate",
            ""
        ).strip()

        if not all([
            date,
            source,
            quantity_text,
            rate_text
        ]):

            return (
                "Date, source, quantity and rate "
                "are required"
            )

        try:

            quantity = float(
                quantity_text
            )

            rate = float(
                rate_text
            )

        except ValueError:

            return (
                "Quantity and rate must be "
                "valid numbers"
            )

        if quantity <= 0:
            return "Quantity must be greater than zero"

        if rate <= 0:
            return "Rate must be greater than zero"

        total_amount = quantity * rate

        connection = get_db_connection()

        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO income
            (
                date,
                source,
                description,
                quantity,
                rate,
                total_amount
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            date,
            source,
            description,
            quantity,
            rate,
            total_amount
        ))

        connection.commit()

        cursor.close()
        connection.close()

        return redirect(
            url_for("income")
        )

    return render_template(
        "income_form.html"
    )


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

    if not login_required():
        return redirect(
            url_for("login")
        )

    connection = get_db_connection()

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute("""
        SELECT
            COALESCE(SUM(total_amount), 0) AS total_income
        FROM income
    """)

    income_result = cursor.fetchone()

    cursor.execute("""
        SELECT
            COALESCE(SUM(amount), 0) AS total_expenses
        FROM expenses
    """)

    expense_result = cursor.fetchone()

    cursor.execute("""
        SELECT
            source,
            COALESCE(SUM(total_amount), 0) AS amount
        FROM income
        GROUP BY source
        ORDER BY amount DESC
    """)

    income_by_source = cursor.fetchall()

    cursor.execute("""
        SELECT
            category,
            COALESCE(SUM(amount), 0) AS amount
        FROM expenses
        GROUP BY category
        ORDER BY amount DESC
    """)

    expenses_by_category = cursor.fetchall()

    cursor.close()
    connection.close()

    total_income = float(
        income_result["total_income"]
    )

    total_expenses = float(
        expense_result["total_expenses"]
    )

    net_profit = (
        total_income - total_expenses
    )

    if total_income > 0:

        profit_margin = (
            net_profit / total_income
        ) * 100

    else:

        profit_margin = 0

    return render_template(
        "profit_loss.html",
        total_income=total_income,
        total_expenses=total_expenses,
        net_profit=net_profit,
        profit_margin=profit_margin,
        income_by_source=income_by_source,
        expenses_by_category=expenses_by_category
    )


# ==========================================================
# RUN APPLICATION
# ==========================================================

if __name__ == "__main__":

    app.run(debug=True)