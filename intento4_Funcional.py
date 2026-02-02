import os
import time
import re
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from urllib import request, parse

CSV_FALTANTES = "2-skus-sin-imagenes.csv"
CSV_DATABASE = "database.csv"
OUTPUT_FOLDER = "./imagenes/"
MAX_NUM = 25  # generar ABX707_01_1 ... ABX707_01_25

COLOR_CODE_MAP = {
    'negro': '01', 'black': '01',
    'azul': '02', 'blue': '02',
    'rojo': '03', 'red': '03',
    'blanco': '04', 'white': '04',
    'amarillo': '05', 'yellow': '05',
    'gris': '06', 'gray': '06', 'grey': '06',
    'rosa': '07', 'pink': '07',
    'naranja': '09', 'orange': '09',
    'morado': '10', 'purple': '10', 'violeta': '10',
    'verde': '11', 'green': '11',
    'plateado': '12', 'silver': '12',
    'dorado': '13', 'gold': '13',
    'burdeos': '15', 'burgundy': '15',
    'verde camo': '16', 'camo': '16',
    'marron': '17', 'brown': '17',
    'fucsia': '19', 'fuchsia': '19'
}

def extraer_color_de_sku(sku):
    try:
        return sku.split("/")[1].zfill(2)
    except:
        return "00"

def crear_carpeta(sku_padre):
    ruta = os.path.join(OUTPUT_FOLDER, sku_padre)
    os.makedirs(ruta, exist_ok=True)
    return ruta

def extract_year_month(url):
    """
    Extrae /AÑO/MES/ desde la URL original.
    Ejemplo: https://.../2024/09/imagen.jpg → ('2024','09')
    """
    m = re.search(r'/(\d{4})/(\d{2})/', url)
    if m:
        return m.group(1), m.group(2)
    return None, None

def descargar_directa(url, ruta_destino):
    try:
        req = request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with request.urlopen(req, timeout=10) as resp:
            if "image" not in resp.headers.get("Content-Type", "").lower():
                return False
            data = resp.read()
        with open(ruta_destino, "wb") as f:
            f.write(data)
        return True
    except:
        return False

def main():
    df_faltantes = pd.read_csv(CSV_FALTANTES)
    df_db = pd.read_csv(CSV_DATABASE)

    df_faltantes["SKU"] = df_faltantes["SKU"].astype(str)
    df_faltantes["SKU_PADRE"] = df_faltantes["SKU_PADRE"].astype(str).str.upper()
    df_db["parent_sku"] = df_db["parent_sku"].astype(str).str.upper()
    df_db["variation_image_url"] = df_db["variation_image_url"].astype(str)

    resultados = []

    for _, row in df_faltantes.iterrows():
        sku = row["SKU"]
        sku_padre = row["SKU_PADRE"]
        color_sku = extraer_color_de_sku(sku)

        print(f"\nProcesando {sku} (PADRE {sku_padre}, COLOR {color_sku})")

        # buscar una URL cualquiera del mismo SKU_PADRE para extraer año/mes
        df_imgs = df_db[df_db["parent_sku"] == sku_padre]

        if df_imgs.empty:
            print("❌ No hay URLs para extraer año/mes")
            continue

        url_base = df_imgs.iloc[0]["variation_image_url"]
        year, month = extract_year_month(url_base)

        if not year or not month:
            print("❌ No se pudo extraer año/mes de la URL:", url_base)
            continue

        carpeta = crear_carpeta(sku_padre)

        # detectar colores presentes en la base de datos
        colores_detectados = set()

        for _, rimg in df_imgs.iterrows():
            url_img = rimg["variation_image_url"]
            # intentar detectar color desde el nombre original
            m = re.search(rf'{sku_padre}_(\d{{2}})_', url_img)
            if m:
                colores_detectados.add(m.group(1))

        # si no detecta colores, usar el del SKU
        if not colores_detectados:
            colores_detectados.add(color_sku)

        print("Colores detectados:", colores_detectados)

        # GENERAR TODA LA SECUENCIA 1..25 PARA CADA COLOR
        for color in colores_detectados:
            for n in range(1, MAX_NUM + 1):

                nombre = f"{sku_padre}_{color}_{n}.jpg"
                url = f"https://b2b.leone1947spain.com/wp-content/uploads/{year}/{month}/{nombre}"
                ruta_destino = os.path.join(carpeta, nombre)

                print(f"  → Probando {url}")

                if os.path.exists(ruta_destino):
                    print("    ↺ Ya existía localmente")
                    resultados.append([sku, sku_padre, color, "YA_EXISTIA", nombre, url])
                    continue

                ok = descargar_directa(url, ruta_destino)

                if ok:
                    print("    ✔ Descargada")
                    resultados.append([sku, sku_padre, color, "DESCARGADA", nombre, url])
                else:
                    print("    ❌ No encontrada")
                    resultados.append([sku, sku_padre, color, "NO_ENCONTRADA", nombre, url])

    df_out = pd.DataFrame(
        resultados,
        columns=["SKU", "SKU_PADRE", "COLOR", "ESTADO", "NOMBRE_IMAGEN", "URL_PROBADA"]
    )
    df_out.to_csv("resultado_secuencias.csv", index=False, encoding="utf-8-sig")

    print("\n✅ Proceso terminado. Secuencias generadas y probadas.")
    print("📄 Log en resultado_secuencias.csv")

if __name__ == "__main__":
    main()
