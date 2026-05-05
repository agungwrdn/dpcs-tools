# Implementation Plan - SQL Server Data Tools

This plan outlines the creation of a Python-based tool to connect to a SQL Server database and manage the `grupdistribusi` table.

## 1. Environment Setup
- **Dependencies**: `pyodbc` for database connectivity.
- **Configuration**: Use a `.env` file to store sensitive credentials (IP, Database, User, Password).

## 2. Core Components
### `db_tools.py`
- Logic to establish a connection using `pyodbc`.
- `upsert_grup_distribusi(data_list)`: Robust logic to Sync (Insert or Update) records based on the `ID` primary key.
- Handles all 19 columns identified in the `grupdistribusi` table.

### `excel_uploader.py`
- Uses `pandas` and `openpyxl` to read `.xlsx` files.
- **Preview Mode**: Compares input data with current DB records.
- **Reporting**: Identifies "New", "Updated", and "Missing" records.
- **Safety**: Requires user confirmation `(y/n)` before writing to the database.
- Maps Excel rows to database records and triggers the sync process.

## 3. Workflow
1.  User provides an Excel file (e.g., `Grupdistribusi.xlsx`).
2.  `excel_uploader.py` reads the file and prepares the data.
3.  `db_tools.py` checks each record by `ID`:
    -   If `ID` exists: **Update** the record.
    -   If `ID` does not exist: **Insert** a new record.
