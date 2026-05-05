from db_tools import SQLServerTool
import os
from dotenv import load_dotenv

load_dotenv()

def test_connection():
    print("Testing database connection...")
    tool = SQLServerTool()
    conn = tool.connect()
    if conn:
        print("SUCCESS: Connected to database.")
        try:
            cursor = conn.cursor()
            # Mencoba query spesifik
            try:
                cursor.execute("SELECT TOP 1 * FROM dbo.grupdistribusi")
                print("SUCCESS: Tabel 'grupdistribusi' ditemukan.")
            except:
                print("INFO: Tabel 'grupdistribusi' tidak ditemukan. Mencari tabel lain...")
                cursor.execute("SELECT TOP 10 name FROM sys.tables")
                tables = cursor.fetchall()
                print("Daftar 10 tabel pertama di database ini:")
                for t in tables:
                    print(f"- {t[0]}")
        except Exception as e:
            print(f"FAILED: Query error: {e}")
        finally:
            tool.close()
    else:
        print("FAILED: Could not connect to database. Check your .env and ODBC Driver.")

if __name__ == "__main__":
    test_connection()
