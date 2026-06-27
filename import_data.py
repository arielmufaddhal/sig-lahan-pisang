import os
import geopandas as gpd
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

# 1. Konfigurasi Koneksi Database Menggunakan URL.create (Lebih Aman)
# Silakan ganti 'PASSWORD_ANDA' dengan password akun postgres Anda
DATABASE_URL = URL.create(
    drivername="postgresql",
    username="postgres",
    password="159753ariel",  # Masukkan password di sini
    host="localhost",
    port=5432,
    database="sig_lahan"
)

engine = create_engine(DATABASE_URL)

# 2. Pemetaan lokasi file GeoJSON ke nama tabel tujuan di PostGIS
data_to_import = {
    "data/geojson_administrasi_wilayah.geojson": "wilayah",
    "data/geojson_curah_hujan.geojson": "curah_hujan",
    "data/geojson_kemiringan_lerang.geojson": "kemiringan",
    "data/geojson_pola_ruang.geojson": "pola_ruang",
    "data/geojson_pisang.geojson": "kesesuaian_lahan"
}

def import_geojson_to_postgis():
    print("--- Memulai Proses Import Data Spasial ---")
    for file_path, table_name in data_to_import.items():
        if not os.path.exists(file_path):
            print(f"[-] Peringatan: File '{file_path}' tidak ditemukan. Periksa nama folder atau file.")
            continue
            
        print(f"[+] Membaca file: {file_path}")
        gdf = gpd.read_file(file_path)
        
        # Memastikan sistem koordinat (CRS) menggunakan EPSG:4326 (WGS 84)
        if gdf.crs is None or gdf.crs.to_epsg() != 4326:
            print(f"    Mengubah proyeksi {table_name} ke EPSG:4326...")
            gdf = gdf.to_crs(epsg=4326)
        
        print(f"[+] Mengimpor ke tabel '{table_name}' di PostGIS...")
        gdf.to_postgis(name=table_name, con=engine, if_exists='replace', index=False)
        print(f"[✓] Tabel '{table_name}' berhasil disimpan.\n")

if __name__ == "__main__":
    import_geojson_to_postgis()
    print("--- Semua data spasial selesai diproses ---")