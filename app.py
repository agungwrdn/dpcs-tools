from fastapi import FastAPI, UploadFile, File, Request, Form, Body
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import uvicorn
import pandas as pd
import io
import os
import json
from db_tools import SQLServerTool
from excel_uploader import compare_insert_only, sanitize_records

app = FastAPI()

# Templates setup
templates = Jinja2Templates(directory="templates")

def is_blank(value):
    return value is None or (isinstance(value, str) and value.strip() == "")

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.post("/analyze")
async def analyze_file(file: UploadFile = File(...)):
    try:
        contents = await file.read()
        # Cari sheet yang namanya 'data' (case-insensitive + strip spasi)
        xl = pd.ExcelFile(io.BytesIO(contents))
        sheet_name = next((s for s in xl.sheet_names if s.strip().lower() == 'data'), None)
        
        if not sheet_name:
            available_sheets = ", ".join(xl.sheet_names)
            return JSONResponse(
                status_code=400, 
                content={"success": False, "error": f"Sheet 'data' tidak ditemukan. Sheet yang tersedia: [{available_sheets}]"}
            )

        df = pd.read_excel(xl, sheet_name=sheet_name)
        # Bersihkan data: Ganti NaN dengan None (NULL) agar aman untuk JSON & SQL
        excel_data = sanitize_records(df.to_dict(orient='records'))

        tool = SQLServerTool()
        try:
            db_data = tool.fetch_all_as_list()

            new_rec, existing_rec = compare_insert_only(excel_data, db_data)
            valid_new_rows, invalid_new_rows, missing_plant_suggestions, missing_kab_suggestions = tool.validate_master_references(new_rec)
            valid_all_rows, _, _, _ = tool.validate_master_references(excel_data)
            prepared_new_rows, generated_count, generated_rows, unresolved_rows = tool.assign_grup_codes(valid_new_rows)
            prepared_all_rows, _, _, _ = tool.assign_grup_codes(valid_all_rows)
            insertable_rows = [row for row in prepared_new_rows if not is_blank(row.get("grup"))]
            upsert_rows = [row for row in prepared_all_rows if not is_blank(row.get("grup"))]

            return {
                "success": True,
                "summary": {
                    "total_excel": len(excel_data),
                    "total_db": len(db_data),
                    "to_insert": len(insertable_rows),
                    "generated_grup": len(generated_rows),
                    "existing": len(existing_rec),
                    "blocked_invalid_refs": len(invalid_new_rows)
                },
                "data_to_insert": sanitize_records(insertable_rows),
                "data_to_upsert": sanitize_records(upsert_rows),
                "generated_grup_rows": sanitize_records(generated_rows),
                "missing_plants": sanitize_records(missing_plant_suggestions),
                "missing_kabs": sanitize_records(missing_kab_suggestions),
                "blocked_invalid_ref_rows": sanitize_records(invalid_new_rows)
            }
        finally:
            tool.close()
    except Exception as e:
        return JSONResponse(status_code=400, content={"success": False, "error": str(e)})

@app.post("/sync")
async def sync_data(data: list = Body(...)):
    def event_stream():
        tool = SQLServerTool()
        try:
            print(f"[sync] Received {len(data)} rows for upsert.", flush=True)
            for event in tool.upsert_grup_distribusi_stream(sanitize_records(data)):
                yield f"data: {json.dumps(event)}\n\n"
            print(f"[sync] Finished processing {len(data)} rows.", flush=True)
        except Exception as e:
            print(f"[sync] Error: {e}", flush=True)
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        finally:
            tool.close()

    return StreamingResponse(event_stream(), media_type="text/event-stream")

@app.post("/delete-all")
async def delete_all_data():
    try:
        tool = SQLServerTool()
        try:
            success = tool.truncate_grup_distribusi()
            if success:
                return {"success": True, "message": "Semua data di database berhasil dihapus."}
            else:
                return JSONResponse(status_code=500, content={"success": False, "error": "Gagal menghapus data dari database."})
        finally:
            tool.close()
    except Exception as e:
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})

@app.post("/reimport")
async def reimport_data(data: list = Body(...)):
    def event_stream():
        tool = SQLServerTool()
        try:
            print(f"[reimport] Truncating table before import...", flush=True)
            yield f"data: {json.dumps({'type': 'progress', 'message': 'Mengosongkan database...', 'processed': 0, 'total': 100})}\n\n"
            
            if tool.truncate_grup_distribusi():
                print(f"[reimport] Table truncated. Received {len(data)} rows for import.", flush=True)
                for event in tool.upsert_grup_distribusi_stream(sanitize_records(data)):
                    yield f"data: {json.dumps(event)}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Gagal mengosongkan database.'})}\n\n"
                
            print(f"[reimport] Finished processing.", flush=True)
        except Exception as e:
            print(f"[reimport] Error: {e}", flush=True)
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        finally:
            tool.close()

    return StreamingResponse(event_stream(), media_type="text/event-stream")

@app.get("/backup")
async def backup_database():
    try:
        tool = SQLServerTool()
        try:
            data = tool.fetch_all_as_list()
            if not data:
                return JSONResponse(status_code=404, content={"success": False, "error": "No data found in database."})
            
            df = pd.DataFrame(data)
            
            # Create Excel in memory
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name='data')
            
            output.seek(0)
            
            headers = {
                'Content-Disposition': 'attachment; filename="backup_grupdistribusi.xlsx"'
            }
            return StreamingResponse(output, headers=headers, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        finally:
            tool.close()
    except Exception as e:
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
