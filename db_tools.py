import pyodbc
import os
import re
from dotenv import load_dotenv
import pandas as pd

# Load environment variables
load_dotenv()

UPSERT_KEY_COLUMNS = [
    'grup',
    'nama_group',
    'parrent',
    'kode_perusahaan',
    'id_produk',
]

class SQLServerTool:
    def __init__(self):
        self.server = os.getenv('DB_SERVER', '34.101.96.144')
        self.database = os.getenv('DB_DATABASE', 'M2DBx1')
        self.username = os.getenv('DB_USERNAME')
        self.password = os.getenv('DB_PASSWORD')
        self.driver = os.getenv('DB_DRIVER', '{ODBC Driver 17 for SQL Server}')
        self.connection = None

    def connect(self):
        """Establish connection to SQL Server."""
        try:
            conn_str = (
                f'DRIVER={self.driver};'
                f'SERVER={self.server};'
                f'DATABASE={self.database};'
                f'UID={self.username};'
                f'PWD={self.password}'
            )
            self.connection = pyodbc.connect(conn_str, autocommit=True)
            print("Successfully connected to the database.")
            return self.connection
        except Exception as e:
            print(f"Error connecting to database: {e}")
            return None

    def fetch_all_as_list(self):
        """Fetch all records from grupdistribusi table and return as list of dicts."""
        if not self.connection:
            self.connect()
        if not self.connection:
            return []
        
        query = "SELECT * FROM dbo.grupdistribusi"
        cursor = self.connection.cursor()
        try:
            cursor.execute(query)
            rows = cursor.fetchall()
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        except Exception as e:
            print(f"Error fetching data: {e}")
            return []

    def fetch_grup_distribusi_dict(self):
        """Fetch all records from grupdistribusi table and return as dict keyed by ID when available."""
        data = self.fetch_all_as_list()
        keyed = {}
        for idx, row in enumerate(data):
            key = row.get('ID')
            if key is None:
                key = idx
            keyed[key] = row
        return keyed

    def _normalize_value(self, value):
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except Exception:
            pass
        return value

    def _is_blank(self, value):
        value = self._normalize_value(value)
        return value is None or (isinstance(value, str) and value.strip() == "")

    def _log(self, message):
        print(message, flush=True)

    def _row_key_signature(self, record, columns=None):
        columns = columns or UPSERT_KEY_COLUMNS
        values = []
        for col in columns:
            values.append(str(self._normalize_value(record.get(col))).strip().upper() if not self._is_blank(record.get(col)) else None)
        return tuple(values)

    def _reference_key(self, value):
        value = self._normalize_value(value)
        if self._is_blank(value):
            return None
        return str(value).strip().upper()

    def fetch_master_plant_map(self):
        if not self.connection:
            self.connect()
        if not self.connection:
            return {}

        cursor = self.connection.cursor()
        try:
            cursor.execute("SELECT id, nama, kab, kode_perusahaan FROM dbo.master_plant")
            rows = cursor.fetchall()
            columns = [column[0] for column in cursor.description]
            return {
                self._reference_key(row[0]): dict(zip(columns, row))
                for row in rows
                if self._reference_key(row[0]) is not None
            }
        except Exception as e:
            self._log(f"Error reading master_plant: {e}")
            return {}

    def fetch_master_kab_map(self):
        if not self.connection:
            self.connect()
        if not self.connection:
            return {}

        cursor = self.connection.cursor()
        try:
            cursor.execute("SELECT id, prop, nama FROM dbo.master_lokasiKab")
            rows = cursor.fetchall()
            columns = [column[0] for column in cursor.description]
            return {
                self._reference_key(row[0]): dict(zip(columns, row))
                for row in rows
                if self._reference_key(row[0]) is not None
            }
        except Exception as e:
            self._log(f"Error reading master_lokasiKab: {e}")
            return {}

    def validate_master_references(self, data_list):
        """
        Validate plant and kab references against master tables.
        Returns valid_rows, invalid_rows, missing_plant_suggestions, missing_kab_suggestions.
        """
        if not self.connection:
            self.connect()
        if not self.connection:
            self._log("No database connection available.")
            return data_list, [], [], []

        plant_map = self.fetch_master_plant_map()
        kab_map = self.fetch_master_kab_map()

        valid_rows = []
        invalid_rows = []
        missing_plants = {}
        missing_kabs = {}

        self._log(
            f"[validate_master_references] Checking {len(data_list)} rows against "
            f"{len(plant_map)} plants and {len(kab_map)} kab entries."
        )

        for record in data_list:
            row = dict(record)
            plant_key = self._reference_key(row.get('plant'))
            kab_key = self._reference_key(row.get('kab'))
            plant_exists = plant_key in plant_map if plant_key else False
            kab_exists = kab_key in kab_map if kab_key else False

            row['__plant_exists'] = plant_exists
            row['__kab_exists'] = kab_exists

            if not plant_exists and plant_key:
                entry = missing_plants.setdefault(plant_key, {
                    'id': plant_key,
                    'count': 0,
                    'sample_kode_perusahaan': None,
                    'sample_id_produk': None,
                    'sample_nama_group': None,
                    'sample_parrent': None,
                    'sample_kab': None,
                })
                entry['count'] += 1
                entry['sample_kode_perusahaan'] = entry['sample_kode_perusahaan'] or row.get('kode_perusahaan')
                entry['sample_id_produk'] = entry['sample_id_produk'] or row.get('id_produk')
                entry['sample_nama_group'] = entry['sample_nama_group'] or row.get('nama_group')
                entry['sample_parrent'] = entry['sample_parrent'] or row.get('parrent')
                entry['sample_kab'] = entry['sample_kab'] or row.get('kab')

            if not kab_exists and kab_key:
                entry = missing_kabs.setdefault(kab_key, {
                    'id': kab_key,
                    'count': 0,
                    'sample_prop': None,
                    'sample_nama_group': None,
                    'sample_kode_perusahaan': None,
                })
                entry['count'] += 1
                entry['sample_prop'] = entry['sample_prop'] or row.get('prop')
                entry['sample_nama_group'] = entry['sample_nama_group'] or row.get('nama_group')
                entry['sample_kode_perusahaan'] = entry['sample_kode_perusahaan'] or row.get('kode_perusahaan')

            if plant_exists and kab_exists:
                valid_rows.append(row)
            else:
                invalid_rows.append(row)

        plant_suggestions = sorted(missing_plants.values(), key=lambda x: (-x['count'], x['id']))
        kab_suggestions = sorted(missing_kabs.values(), key=lambda x: (-x['count'], x['id']))

        self._log(
            f"[validate_master_references] valid={len(valid_rows)}, invalid={len(invalid_rows)}, "
            f"missing_plant={len(plant_suggestions)}, missing_kab={len(kab_suggestions)}"
        )
        return valid_rows, invalid_rows, plant_suggestions, kab_suggestions

    def _group_prefix(self, record):
        kode_perusahaan = self._normalize_value(record.get('kode_perusahaan'))
        id_produk = self._normalize_value(record.get('id_produk'))

        if self._is_blank(kode_perusahaan) or self._is_blank(id_produk):
            return None

        kode_text = str(kode_perusahaan).strip().upper()
        id_text = str(id_produk).strip().upper()
        first_letter = next((ch for ch in kode_text if ch.isalpha()), None)
        if not first_letter:
            return None

        return f"{first_letter}{id_text}"

    def _group_sequence_from_value(self, grup_value, prefix):
        if self._is_blank(grup_value) or self._is_blank(prefix):
            return None

        text = str(grup_value).strip().upper()
        prefix = str(prefix).strip().upper()
        if not text.startswith(prefix):
            return None

        suffix = text[len(prefix):]
        match = re.fullmatch(r"(\d{3})", suffix)
        if not match:
            return None

        return int(match.group(1))

    def _group_identity(self, record):
        """
        Business identity for a group:
        nama_group + parrent + kode_perusahaan + id_produk
        """
        nama_group = self._normalize_value(record.get('nama_group'))
        parrent = self._normalize_value(record.get('parrent'))
        kode_perusahaan = self._normalize_value(record.get('kode_perusahaan'))
        id_produk = self._normalize_value(record.get('id_produk'))

        if any(self._is_blank(v) for v in [nama_group, parrent, kode_perusahaan, id_produk]):
            return None

        return (
            str(nama_group).strip().upper(),
            str(parrent).strip().upper(),
            str(kode_perusahaan).strip().upper(),
            str(id_produk).strip().upper(),
        )

    def assign_grup_codes(self, data_list):
        """
        Fill empty grup values using the pattern:
        <first letter of kode_perusahaan><id_produk><3-digit running number>
        """
        if not self.connection:
            self.connect()
        if not self.connection:
            self._log("No database connection available.")
            return data_list, 0, [], data_list

        if not data_list:
            return [], 0, [], []

        cursor = self.connection.cursor()
        self._log(f"[assign_grup_codes] Loading existing grup references for {len(data_list)} incoming rows...")
        cursor.execute(
            "SELECT grup, nama_group, parrent, kode_perusahaan, id_produk "
            "FROM dbo.grupdistribusi"
        )
        existing_rows = []
        try:
            rows = cursor.fetchall()
            columns = [column[0] for column in cursor.description]
            existing_rows = [dict(zip(columns, row)) for row in rows]
            self._log(f"[assign_grup_codes] Loaded {len(existing_rows)} existing rows from database.")
        except Exception as e:
            self._log(f"Error reading existing grup codes: {e}")
            return data_list, 0, [], data_list

        next_sequence = {}
        identity_to_group = {}
        for row in existing_rows:
            prefix = self._group_prefix(row)
            identity = self._group_identity(row)
            current_group = self._normalize_value(row.get('grup'))

            if identity and not self._is_blank(current_group):
                identity_to_group.setdefault(identity, str(current_group).strip().upper())

            if not prefix:
                continue
            seq = self._group_sequence_from_value(current_group, prefix)
            if seq is None:
                continue
            next_sequence[prefix] = max(next_sequence.get(prefix, 0), seq)

        for record in data_list:
            prefix = self._group_prefix(record)
            identity = self._group_identity(record)
            current_group = self._normalize_value(record.get('grup'))

            if identity and not self._is_blank(current_group):
                identity_to_group[identity] = str(current_group).strip().upper()

            if not prefix:
                continue
            existing_seq = self._group_sequence_from_value(current_group, prefix)
            if existing_seq is not None:
                next_sequence[prefix] = max(next_sequence.get(prefix, 0), existing_seq)

        generated_rows = []
        unresolved_rows = []
        generated_count = 0
        normalized_records = []

        for record in data_list:
            row = dict(record)
            current_group = self._normalize_value(row.get('grup'))
            identity = self._group_identity(row)

            if identity and identity in identity_to_group:
                row['grup'] = identity_to_group[identity]
            elif self._is_blank(current_group):
                prefix = self._group_prefix(row)
                if prefix:
                    next_sequence[prefix] = next_sequence.get(prefix, 0) + 1
                    row['grup'] = f"{prefix}{next_sequence[prefix]:03d}"
                    generated_count += 1
                    if identity:
                        identity_to_group[identity] = row['grup']
                    generated_rows.append(row)
                else:
                    unresolved_rows.append(row)

            if self._is_blank(current_group) and not self._is_blank(row.get('grup')) and row not in generated_rows:
                generated_rows.append(row)
            normalized_records.append(row)

        self._log(
            f"[assign_grup_codes] Generated {generated_count} grup codes, "
            f"{len(unresolved_rows)} rows unresolved."
        )
        return normalized_records, generated_count, generated_rows, unresolved_rows

    def upsert_grup_distribusi(self, data_list):
        """
        Upsert records by the business key:
        grup + nama_group + parrent + kode_perusahaan + id_produk
        """
        if not self.connection:
            self.connect()
        if not self.connection:
            self._log("No database connection available.")
            return

        if not data_list:
            self._log("No data provided.")
            return

        cursor = self.connection.cursor()
        valid_rows, invalid_rows, missing_plant_suggestions, missing_kab_suggestions = self.validate_master_references(data_list)
        if invalid_rows:
            self._log(
                f"[upsert] Skipping {len(invalid_rows)} rows with missing master references "
                f"(missing_plant={len(missing_plant_suggestions)}, missing_kab={len(missing_kab_suggestions)})."
            )
        data_list, generated_count, generated_rows, unresolved_rows = self.assign_grup_codes(valid_rows)
        total_rows = len(data_list)
        self._log(f"[upsert] Start processing {total_rows} rows.")

        all_columns = [
            'grup', 'plant', 'kab', 'prop', 'alut', 'load_size', 'leadtime',
            'safety_stok', 'parrent', 'nama_group', 'gross_req', 'kode_perusahaan',
            'id_produk', 'leader', 'bentuk', 'maxload_truk', 'maxload_kapalcurah',
            'maxload_kapalkantong'
        ]

        key_columns = UPSERT_KEY_COLUMNS
        update_columns = [col for col in all_columns if col not in key_columns]
        key_sql = {
            'grup': 'UPPER(LTRIM(RTRIM(grup)))',
            'nama_group': 'UPPER(LTRIM(RTRIM(nama_group)))',
            'parrent': 'UPPER(LTRIM(RTRIM(parrent)))',
            'kode_perusahaan': 'UPPER(LTRIM(RTRIM(kode_perusahaan)))',
            'id_produk': 'UPPER(LTRIM(RTRIM(id_produk)))',
        }

        select_sql = (
            "SELECT COUNT(*) FROM dbo.grupdistribusi "
            f"WHERE {' AND '.join([f'{key_sql[col]} = ?' for col in key_columns])}"
        )
        insert_sql = f"INSERT INTO dbo.grupdistribusi ({', '.join(all_columns)}) VALUES ({', '.join(['?' for _ in all_columns])})"
        update_sql = (
            "UPDATE dbo.grupdistribusi SET "
            + ", ".join([f"{col} = ?" for col in update_columns])
            + f" WHERE {' AND '.join([f'{key_sql[col]} = ?' for col in key_columns])}"
        )

        inserted_count = 0
        updated_count = 0
        blocked_empty_grup = 0
        processed_count = 0
        progress_step = max(1, total_rows // 20)

        try:
            for record in data_list:
                row_data = {col: self._normalize_value(record.get(col)) for col in all_columns}

                if self._is_blank(row_data.get('grup')):
                    blocked_empty_grup += 1
                    continue

                key_values = [row_data[col] for col in key_columns]
                cursor.execute(select_sql, tuple(key_values))
                exists = cursor.fetchone()[0] > 0

                if exists:
                    update_values = [row_data[col] for col in update_columns]
                    update_values.extend(key_values)
                    cursor.execute(update_sql, tuple(update_values))
                    updated_count += 1
                else:
                    insert_values = [row_data[col] for col in all_columns]
                    cursor.execute(insert_sql, tuple(insert_values))
                    inserted_count += 1

                processed_count += 1
                if processed_count == 1 or processed_count % progress_step == 0 or processed_count == total_rows:
                    self._log(
                        f"[upsert] {processed_count}/{total_rows} rows processed "
                        f"(inserted={inserted_count}, updated={updated_count}, skipped_empty={blocked_empty_grup})"
                    )

            self._log(
                f"Upsert complete: {inserted_count} inserted, {updated_count} updated, "
                f"{generated_count} generated grup codes, {blocked_empty_grup} blocked because 'grup' is empty."
            )
            if unresolved_rows:
                self._log(f"Warning: {len(unresolved_rows)} rows still had empty grup because prefix could not be built.")
            if invalid_rows:
                self._log(
                    f"Suggestion: create/repair {len(missing_plant_suggestions)} plant refs and "
                    f"{len(missing_kab_suggestions)} kab refs before retrying."
                )
        except Exception as e:
            self._log(f"Error during upsert: {e}")

    def upsert_grup_distribusi_stream(self, data_list):
        """
        Stream upsert progress events for UI consumption.
        Yields dicts with phase/progress/message and final result.
        """
        if not self.connection:
            self.connect()
        if not self.connection:
            msg = "No database connection available."
            self._log(msg)
            yield {"type": "error", "message": msg}
            return

        if not data_list:
            msg = "No data provided."
            self._log(msg)
            yield {"type": "error", "message": msg}
            return

        cursor = self.connection.cursor()
        valid_rows, invalid_rows, missing_plant_suggestions, missing_kab_suggestions = self.validate_master_references(data_list)
        if invalid_rows:
            msg = (
                f"[upsert] Skipping {len(invalid_rows)} rows with missing master references "
                f"(missing_plant={len(missing_plant_suggestions)}, missing_kab={len(missing_kab_suggestions)})."
            )
            self._log(msg)
            yield {
                "type": "validation",
                "valid_rows": len(valid_rows),
                "invalid_rows": len(invalid_rows),
                "missing_plants": missing_plant_suggestions,
                "missing_kabs": missing_kab_suggestions,
                "message": msg,
            }

        data_list, generated_count, generated_rows, unresolved_rows = self.assign_grup_codes(valid_rows)
        total_rows = len(data_list)
        self._log(f"[upsert] Start processing {total_rows} rows.")
        yield {
            "type": "start",
            "total_rows": total_rows,
            "message": f"[upsert] Start processing {total_rows} rows."
        }

        all_columns = [
            'grup', 'plant', 'kab', 'prop', 'alut', 'load_size', 'leadtime',
            'safety_stok', 'parrent', 'nama_group', 'gross_req', 'kode_perusahaan',
            'id_produk', 'leader', 'bentuk', 'maxload_truk', 'maxload_kapalcurah',
            'maxload_kapalkantong'
        ]

        key_columns = UPSERT_KEY_COLUMNS
        update_columns = [col for col in all_columns if col not in key_columns]
        key_sql = {
            'grup': 'UPPER(LTRIM(RTRIM(grup)))',
            'nama_group': 'UPPER(LTRIM(RTRIM(nama_group)))',
            'parrent': 'UPPER(LTRIM(RTRIM(parrent)))',
            'kode_perusahaan': 'UPPER(LTRIM(RTRIM(kode_perusahaan)))',
            'id_produk': 'UPPER(LTRIM(RTRIM(id_produk)))',
        }

        select_sql = (
            "SELECT COUNT(*) FROM dbo.grupdistribusi "
            f"WHERE {' AND '.join([f'{key_sql[col]} = ?' for col in key_columns])}"
        )
        insert_sql = f"INSERT INTO dbo.grupdistribusi ({', '.join(all_columns)}) VALUES ({', '.join(['?' for _ in all_columns])})"
        update_sql = (
            "UPDATE dbo.grupdistribusi SET "
            + ", ".join([f"{col} = ?" for col in update_columns])
            + f" WHERE {' AND '.join([f'{key_sql[col]} = ?' for col in key_columns])}"
        )

        inserted_count = 0
        updated_count = 0
        blocked_empty_grup = 0
        processed_count = 0
        progress_step = max(1, total_rows // 20)

        try:
            for record in data_list:
                row_data = {col: self._normalize_value(record.get(col)) for col in all_columns}

                if self._is_blank(row_data.get('grup')):
                    blocked_empty_grup += 1
                    processed_count += 1
                    continue

                key_values = [row_data[col] for col in key_columns]
                cursor.execute(select_sql, tuple(key_values))
                exists = cursor.fetchone()[0] > 0

                if exists:
                    update_values = [row_data[col] for col in update_columns]
                    update_values.extend(key_values)
                    cursor.execute(update_sql, tuple(update_values))
                    updated_count += 1
                else:
                    insert_values = [row_data[col] for col in all_columns]
                    cursor.execute(insert_sql, tuple(insert_values))
                    inserted_count += 1

                processed_count += 1
                if processed_count == 1 or processed_count % progress_step == 0 or processed_count == total_rows:
                    message = (
                        f"[upsert] {processed_count}/{total_rows} rows processed "
                        f"(inserted={inserted_count}, updated={updated_count}, skipped_empty={blocked_empty_grup})"
                    )
                    self._log(message)
                    yield {
                        "type": "progress",
                        "processed": processed_count,
                        "total": total_rows,
                        "inserted": inserted_count,
                        "updated": updated_count,
                        "skipped_empty": blocked_empty_grup,
                        "message": message
                    }

            complete_message = (
                f"Upsert complete: {inserted_count} inserted, {updated_count} updated, "
                f"{generated_count} generated grup codes, {blocked_empty_grup} blocked because 'grup' is empty."
            )
            self._log(complete_message)
            if unresolved_rows:
                warn_message = f"Warning: {len(unresolved_rows)} rows still had empty grup because prefix could not be built."
                self._log(warn_message)
            yield {
                "type": "done",
                "inserted": inserted_count,
                "updated": updated_count,
                "generated_count": generated_count,
                "blocked_empty_grup": blocked_empty_grup,
                "invalid_rows": len(invalid_rows),
                "missing_plants": missing_plant_suggestions,
                "missing_kabs": missing_kab_suggestions,
                "unresolved_rows": len(unresolved_rows),
                "generated_rows": len(generated_rows),
                "message": complete_message
            }
        except Exception as e:
            error_message = f"Error during upsert: {e}"
            self._log(error_message)
            yield {"type": "error", "message": error_message}

    def insert_grup_distribusi(self, data_list):
        """
        Backward-compatible alias for upsert.
        """
        return self.upsert_grup_distribusi(data_list)

    def truncate_grup_distribusi(self):
        """Delete all records from grupdistribusi table."""
        if not self.connection:
            self.connect()
        if not self.connection:
            return False
        
        cursor = self.connection.cursor()
        try:
            # Using DELETE because TRUNCATE might have permission issues or constraint issues
            cursor.execute("DELETE FROM dbo.grupdistribusi")
            self._log("All records deleted from grupdistribusi.")
            return True
        except Exception as e:
            self._log(f"Error deleting data: {e}")
            return False

    def close(self):
        if self.connection:
            self.connection.close()
            self._log("Connection closed.")

if __name__ == "__main__":
    tool = SQLServerTool()
    # Fetch example
    print("Fetching data...")
    data = tool.fetch_all_as_list()
    if data:
        print(f"Found {len(data)} records.")
    tool.close()
