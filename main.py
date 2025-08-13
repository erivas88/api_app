from fastapi import FastAPI, HTTPException, Query
import mysql.connector
from mysql.connector import Error
from datetime import datetime, timedelta,timezone
from pydantic import BaseModel
from typing import Any, List
from zoneinfo import ZoneInfo
import os
import decimal

app = FastAPI()
DB_CONFIG = {
    "host": "",
    "user": "",
    "password": "",
    "database": "", 
    "port": 3306
}


TZ = ZoneInfo("America/Santiago")

class SeriesReq(BaseModel):
    estacion: Any
    parametro: Any
    periodo: Any

def _num(v):
    # Conversión segura para Decimal → int/float
    if isinstance(v, decimal.Decimal):
        try:
            return int(v) if v == int(v) else float(v)
        except Exception:
            return float(v)
    return v


@app.get("/sectores")
def get_sectores():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id_sector AS id_sistema, sector AS nombre_sistema FROM sectores;")
        result = cursor.fetchall()
        return {"data": result}
    except Error as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass

@app.get("/estaciones")
def get_estaciones(sector: int = Query(..., description="ID de sector, ej: 1")):
    """
    Llama al SP: CALL GetEstacionesBySector(:sector)
    Devuelve: [{id_estacion, nombre_estacion}, ...]
    """
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        cursor.callproc('GetEstacionesBySector', [sector])
        rows = []
        for result in cursor.stored_results():
            rows = result.fetchall()
            break
        data = [
            {
                "id_estacion": r.get("estacion_id"),
                "nombre_estacion": r.get("nombre"),
            }
            for r in rows
        ]
        return data
    except Error as e:
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass

@app.get("/parametros")
def get_parametros(estacion: int = Query(..., description="ID de estación, ej: 134")):
    """
    Llama al SP: CALL GetSensoresByEstacion_app(:estacion)
    Devuelve: [{id_parametro, parametro}, ...]
    """
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        cursor.callproc('GetSensoresByEstacion', [estacion])
        rows = []
        for result in cursor.stored_results():
            rows = result.fetchall()
            break
        data = [
            {
                "id_parametro": r.get("sensor_id"),
                "parametro": r.get("tipo")
            }
            for r in rows
        ]

        return data

    except Error as e:
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass



def _to_int(x):
    try:
        return int(str(x).strip())
    except Exception:
        return None

@app.post("/series_data")
def series_data(req: SeriesReq):
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)

        # Llama al SP
        cursor.callproc('GetSensorData', [req.estacion, req.parametro, req.periodo])

        rows: List[dict] = []
        for result in cursor.stored_results():
            rows = result.fetchall()
            break

        # --- Metadata (del 1er registro si existe) ---
        header = {}
        if rows:
            sample = rows[0]
            candidate_keys = [
                "estacion", "sensor", "tipo_variable", "unidad",
                "yAxis", "limite_superior", "limite_inferior",
                "decimales", "decimales_serie", "plotlines", "nota", "plotData"
            ]
            for k in candidate_keys:
                if k in sample and k not in ("fecha_hora", "valor"):
                    header[k] = _num(sample[k])

        # --- Serie t/v ---
        data = []
        for r in rows:
            dt = r.get("fecha_hora")
            val = r.get("valor")
            if dt is None or val is None:
                continue

            if isinstance(dt, datetime) and dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ)

            t_ms = int(dt.timestamp() * 1000)
            v = round(float(_num(val)), 1)
            data.append({"t": t_ms, "v": v})

        # --- Legend por periodo ---
        periodo_int = _to_int(req.periodo)
        legend_map = {1: "Hoy", 2: "Últimos 7 días"}
        legend = legend_map.get(periodo_int, "")

        return {**header, "legend": legend, "data": data}

    except Error as e:
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        try:
            cursor.close()
            conn.close()
        except Exception:
            pass