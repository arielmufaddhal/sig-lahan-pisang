from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from pydantic import BaseModel
import json

app = FastAPI(title="API SIG Kesesuaian Lahan")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_URL = URL.create(
    drivername="postgresql",
    username="postgres",
    password="159753ariel",
    host="localhost",
    port=5432,
    database="sig_lahan"
)
engine = create_engine(DATABASE_URL)

@app.get("/")
def read_root():
    return {"message": "Sistem API SIG Aktif"}


# Endpoint 1: Daftar Layer
@app.get("/layers")
def get_layers():
    return {
        "layers": [
            {"nama": "wilayah",           "deskripsi": "Administrasi Wilayah"},
            {"nama": "curah_hujan",        "deskripsi": "Curah Hujan Tahunan"},
            {"nama": "kemiringan",         "deskripsi": "Kemiringan Lereng"},
            {"nama": "pola_ruang",         "deskripsi": "Pola Ruang RTRW"},
            {"nama": "kesesuaian_lahan",   "deskripsi": "Kesesuaian Lahan Pisang"}
        ]
    }


# Endpoint 2: GeoJSON per layer
@app.get("/layer/{nama_layer}/geojson")
def get_layer_geojson(nama_layer: str):
    tabel_valid = ["wilayah", "curah_hujan", "kemiringan", "pola_ruang", "kesesuaian_lahan"]
    if nama_layer not in tabel_valid:
        raise HTTPException(status_code=404, detail="Layer tidak ditemukan")

    try:
        with engine.connect() as conn:
            query = text(f"""
                SELECT jsonb_build_object(
                    'type', 'FeatureCollection',
                    'features', COALESCE(jsonb_agg(features.feature), '[]'::jsonb)
                ) as geojson
                FROM (
                  SELECT jsonb_build_object(
                    'type',       'Feature',
                    'geometry',   ST_AsGeoJSON(geometry)::jsonb,
                    'properties', to_jsonb(inputs) - 'geometry'
                  ) AS feature
                  FROM (SELECT * FROM {nama_layer}) inputs
                ) features;
            """)
            result = conn.execute(query).scalar()

            if isinstance(result, str):
                return json.loads(result)
            return result if result else {"type": "FeatureCollection", "features": []}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Endpoint 3: Info per titik klik (kemiringan ditampilkan dalam persen)
@app.get("/suitability")
def get_suitability(lat: float, lon: float):
    tables = ["wilayah", "curah_hujan", "kemiringan", "pola_ruang", "kesesuaian_lahan"]
    data_agregat = {}

    try:
        with engine.connect() as conn:
            for table in tables:
                query = text(f"""
                    SELECT row_to_json(t)
                    FROM (
                        SELECT * FROM {table}
                        WHERE ST_Intersects(
                            geometry,
                            ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)
                        )
                    ) t;
                """)
                result = conn.execute(query, {"lon": lon, "lat": lat}).fetchone()

                if result and result[0]:
                    row_data = result[0]
                    row_data.pop('geometry', None)
                    row_data.pop('id', None)

                    # ── Normalisasi kemiringan ke format persen ──────────────
                    if table == "kemiringan":
                        nilai_lereng = None
                        for kolom in ['kemiringan', 'lereng', 'slope', 'kelas']:
                            if kolom in row_data and row_data[kolom] not in (None, '', '-'):
                                nilai_lereng = row_data[kolom]
                                break

                        if nilai_lereng is not None:
                            val = str(nilai_lereng).strip()
                            if val and not val.endswith('%') and not any(c.isalpha() for c in val):
                                try:
                                    angka = float(val)
                                    row_data['kemiringan_persen'] = f"{angka:.1f}%"
                                except ValueError:
                                    row_data['kemiringan_persen'] = val
                            else:
                                row_data['kemiringan_persen'] = val
                        else:
                            row_data['kemiringan_persen'] = "-"

                    data_agregat[table] = row_data

        if data_agregat:
            return {"status": "success", "data": data_agregat}
        else:
            return {"status": "not_found", "message": "Titik di luar jangkauan data."}

    except Exception as e:
        print(f"GAGAL CEK LOKASI: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


class AreaRequest(BaseModel):
    geometry: dict


# Endpoint 4: Analisis luas area polygon yang digambar
@app.post("/analyze")
def analyze_area(payload: AreaRequest):
    geom_json = json.dumps(payload.geometry)
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT
                    suai_lahan AS kelas,
                    SUM(ST_Area(
                        ST_Intersection(
                            ST_MakeValid(geometry),
                            ST_SetSRID(ST_GeomFromGeoJSON(:geom), 4326)
                        )::geography
                    )) AS total_luas_m2
                FROM kesesuaian_lahan
                WHERE ST_Intersects(
                    ST_MakeValid(geometry),
                    ST_SetSRID(ST_GeomFromGeoJSON(:geom), 4326)
                )
                GROUP BY suai_lahan
                ORDER BY suai_lahan
            """)
            results = conn.execute(query, {"geom": geom_json}).fetchall()
            analisis = [
                {"kelas": row[0] if row[0] else "Lainnya", "luas_m2": round(row[1], 2)}
                for row in results
            ]
            return {"status": "success", "analisis": analisis}

    except Exception as e:
        print(f"GAGAL ANALYZE AREA: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


# Endpoint 5: Statistik kesesuaian lahan keseluruhan
@app.get("/statistik-kesesuaian")
def get_statistik_kesesuaian():
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT
                    suai_lahan AS kelas,
                    ROUND(
                        SUM(ST_Area(geometry::geography))::numeric, 2
                    ) AS luas_m2
                FROM kesesuaian_lahan
                GROUP BY suai_lahan
                ORDER BY suai_lahan
            """)
            results = conn.execute(query).fetchall()
            statistik = [
                {"kelas": row[0] if row[0] else "Lainnya", "luas_m2": float(row[1])}
                for row in results
            ]
            return {"status": "success", "statistik": statistik}

    except Exception as e:
        print(f"GAGAL STATISTIK: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


# Endpoint 6: Rekomendasi lahan (overlay pola_ruang × kesesuaian_lahan × kriteria lengkap)
@app.get("/rekomendasi")
def get_rekomendasi_lahan():
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT jsonb_build_object(
                    'type', 'FeatureCollection',
                    'features', COALESCE(jsonb_agg(features.feature), '[]'::jsonb)
                ) AS geojson
                FROM (
                    SELECT jsonb_build_object(
                        'type',     'Feature',
                        'geometry', ST_AsGeoJSON(geom)::jsonb,
                        'properties', jsonb_build_object(
                            'kesesuaian',  suai_lahan,
                            'pola_ruang',  nama_pola,
                            'curah_hujan', kelas_ch,
                            'kemiringan',  kemiringan_val
                        )
                    ) AS feature
                    FROM (
                        SELECT
                            k.suai_lahan,
                            p."NAMOBJ"                              AS nama_pola,
                            ch."CH"                                 AS kelas_ch,       -- PERBAIKAN: Langsung tembak nama kolom CH
                            km."KL"                                 AS kemiringan_val, -- PERBAIKAN: Langsung tembak nama kolom KL
                            ST_Intersection(
                                ST_MakeValid(k.geometry),
                                ST_MakeValid(p.geometry)
                            )                                       AS geom
                        FROM kesesuaian_lahan k
                        JOIN pola_ruang p
                            ON ST_Intersects(k.geometry, p.geometry)
                           AND p."NAMOBJ" ~* '(pertanian|perkebunan)'
                        JOIN curah_hujan ch
                            ON ST_Intersects(k.geometry, ch.geometry)
                           AND ch."CH"::text ~* '(sedang|tinggi|[1-9][5-9][0-9]{2}|[2-9][0-9]{3})'
                        JOIN kemiringan km
                            ON ST_Intersects(k.geometry, km.geometry)
                           AND km."KL"::text ~* '(< ?15|0-8|8-15|datar|landai)'
                        WHERE k.suai_lahan IN ('S1', 'S2')
                    ) sub
                    WHERE ST_GeometryType(geom) IN ('ST_Polygon', 'ST_MultiPolygon')
                      AND NOT ST_IsEmpty(geom)
                ) features;
            """)
            result = conn.execute(query).scalar()

            if isinstance(result, str):
                return json.loads(result)
            return result if result else {"type": "FeatureCollection", "features": []}

    except Exception as e:
        print(f"GAGAL ANALISIS REKOMENDASI: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint 7: Analisis Alih Fungsi (Sesuai S1/S2, tapi BUKAN zona pertanian/perkebunan)
@app.get("/alih-fungsi")
def get_alih_fungsi():
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT jsonb_build_object(
                    'type', 'FeatureCollection',
                    'features', COALESCE(jsonb_agg(features.feature), '[]'::jsonb)
                ) AS geojson
                FROM (
                    SELECT jsonb_build_object(
                        'type',     'Feature',
                        'geometry', ST_AsGeoJSON(geom)::jsonb,
                        'properties', jsonb_build_object(
                            'kesesuaian', suai_lahan,
                            'pola_ruang', nama_pola
                        )
                    ) AS feature
                    FROM (
                        SELECT
                            k.suai_lahan,
                            p."NAMOBJ" AS nama_pola,
                            ST_Intersection(ST_MakeValid(k.geometry), ST_MakeValid(p.geometry)) AS geom
                        FROM kesesuaian_lahan k
                        JOIN pola_ruang p ON ST_Intersects(k.geometry, p.geometry)
                        WHERE k.suai_lahan IN ('S1', 'S2')
                          -- Mencari yang bukan pertanian/perkebunan (misal: semak belukar, lahan kosong)
                          AND p."NAMOBJ" !~* '(pertanian|perkebunan)'
                    ) sub
                    WHERE ST_GeometryType(geom) IN ('ST_Polygon', 'ST_MultiPolygon')
                      AND NOT ST_IsEmpty(geom)
                ) features;
            """)
            result = conn.execute(query).scalar()
            
            if isinstance(result, str): return json.loads(result)
            return result if result else {"type": "FeatureCollection", "features": []}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint Debug: daftar kolom tabel pola_ruang
@app.get("/debug-kolom")
def debug_kolom():
    try:
        with engine.connect() as conn:
            query = text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'pola_ruang'"
            )
            result = conn.execute(query).fetchall()
            daftar_kolom = [row[0] for row in result]
            print("\n" + "="*50)
            print("DAFTAR KOLOM DI TABEL POLA_RUANG:")
            for k in daftar_kolom:
                print(f"- '{k}'")
            print("="*50 + "\n")
            return {"status": "success", "kolom": daftar_kolom}
    except Exception as e:
        return {"status": "error", "detail": str(e)}