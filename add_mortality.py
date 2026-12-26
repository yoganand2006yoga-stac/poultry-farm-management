import os
from dotenv import load_dotenv
import mysql.connector

load_dotenv()

conn = mysql.connector.connect(
    host=os.getenv("MYSQL_HOST"),
    user=os.getenv("MYSQL_USER"),
    password=os.getenv("MYSQL_PASSWORD"),
    database=os.getenv("MYSQL_DATABASE"),
    connection_timeout=10
)

cursor = conn.cursor()

try:
    cursor.execute("SHOW COLUMNS FROM chickens LIKE 'mortality'")
    result = cursor.fetchone()

    if result:
        print("Mortality column already exists.")
    else:
        print("Adding mortality column...")
        cursor.execute("""
            ALTER TABLE chickens
            ADD COLUMN mortality INT NOT NULL DEFAULT 0
        """)
        conn.commit()
        print("Mortality column added successfully!")

finally:
    cursor.close()
    conn.close()