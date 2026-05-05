import pandas as pd
import sys
from db_tools import SQLServerTool

def normalize_value(value):
    """Convert pandas/NumPy null-like values to plain None."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    return value

def sanitize_records(records):
    """Make a list of dicts safe for JSON and database writes."""
    sanitized = []
    for row in records:
        sanitized.append({key: normalize_value(val) for key, val in row.items()})
    return sanitized

def is_blank(value):
    value = normalize_value(value)
    return value is None or (isinstance(value, str) and value.strip() == "")

KEY_COLUMNS = [
    "grup",
    "kode_perusahaan",
    "id_produk",
]

def _build_column_pairs(excel_rows, db_rows):
    """
    Return matched (excel_col, db_col) pairs for the comparison key.
    Comparison ignores ID and only uses the specified business key columns.
    """
    if not excel_rows or not db_rows:
        return []

    excel_cols = list(excel_rows[0].keys())
    db_cols = list(db_rows[0].keys())
    excel_lookup = {col.strip().lower(): col for col in excel_cols}
    db_lookup = {str(col).strip().lower(): col for col in db_cols if col is not None}

    column_pairs = []
    for key_col in KEY_COLUMNS:
        excel_col = excel_lookup.get(key_col)
        db_col = db_lookup.get(key_col)
        if excel_col is not None and db_col is not None:
            column_pairs.append((excel_col, db_col))

    return column_pairs

def _row_signature(row, column_pairs, source="excel"):
    values = []
    for excel_col, db_col in column_pairs:
        key = excel_col if source == "excel" else db_col
        values.append(normalize_value(row.get(key)))
    return tuple(values)

def compare_insert_only(excel_data, db_data):
    """
    Compare Excel data with Database data using the business key columns.
    Returns:
      - new_list: rows that do not exist in DB and should be inserted
      - existing_list: rows that already exist in DB and will be skipped
    """
    column_pairs = _build_column_pairs(excel_data, db_data)
    new_list = []
    existing_list = []

    db_signatures = set()
    for row in db_data:
        db_signatures.add(_row_signature(row, column_pairs, source="db"))

    for row in excel_data:
        row_sig = _row_signature(row, column_pairs, source="excel")

        if row_sig not in db_signatures:
            new_list.append(row)
        else:
            existing_list.append(row)

    return new_list, existing_list

def compare_data(excel_data, db_data):
    """Backward-compatible alias for insert-only comparison."""
    return compare_insert_only(excel_data, db_data)

def upload_excel_to_db(file_path):
    print(f"\n--- Analisis File: {file_path} ---")
    try:
        # Cari sheet yang namanya 'data' (case-insensitive + strip spasi)
        xl = pd.ExcelFile(file_path)
        sheet_name = next((s for s in xl.sheet_names if s.strip().lower() == 'data'), None)
        
        if not sheet_name:
            available = ", ".join(xl.sheet_names)
            print(f"Error: Sheet 'data' tidak ditemukan. Tersedia: [{available}]")
            return

        df = pd.read_excel(xl, sheet_name=sheet_name)
        # Bersihkan data: Ganti NaN dengan None (NULL) agar aman untuk JSON & SQL
        excel_data = sanitize_records(df.to_dict(orient='records'))
        
        # 2. Fetch DB Data
        tool = SQLServerTool()
        db_data = tool.fetch_all_as_list()
        
        # 3. Compare
        new_rec, existing_rec = compare_insert_only(excel_data, db_data)
        prepared_rows, generated_count, generated_rows, unresolved_rows = tool.assign_grup_codes(new_rec)
        insertable_rows = [row for row in prepared_rows if not is_blank(row.get("grup"))]
        
        # 4. Report Summary
        print(f"Total Data di Excel: {len(excel_data)}")
        print(f"Total Data di DB   : {len(db_data)}")
        print(f"---------------------------------")
        print(f"[*] Data Baru (Akan di-Upsert)  : {len(insertable_rows)}")
        print(f"[*] Grup digenerate           : {generated_count}")
        print(f"[*] Data yang sudah ada di DB   : {len(existing_rec)}")
        print(f"[*] Data grup belum bisa dibuat : {len(unresolved_rows)}")
        print(f"---------------------------------")

        if len(insertable_rows) == 0:
            print("Tidak ada perubahan yang perlu diproses.")
            tool.close()
            return

        # 5. Confirmation
        confirm = input("Apakah Anda ingin melanjutkan proses upsert data? (y/n): ")
        if confirm.lower() == 'y':
            print("Memproses upsert data...")
            tool.upsert_grup_distribusi(insertable_rows)
            print("Proses selesai.")
        else:
            print("Proses dibatalkan oleh user.")
            
        tool.close()
        
    except Exception as e:
        print(f"Error processing Excel file: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python excel_uploader.py <path_to_excel_file>")
        # Example for the user's files:
        # python excel_uploader.py Grupdistribusi.xlsx
    else:
        file_path = sys.argv[1]
        upload_excel_to_db(file_path)
