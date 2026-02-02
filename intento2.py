import os
import re
import requests
import pandas as pd

CSV_FALTANTES = "2-skus-sin-imagenes.csv"
CSV_DATABASE = "database.csv"
OUTPUT_FOLDER = "./imagenes/"

def extraer_color_de_sku(sku: str) -> str:
    """
    De un SKU tipo AC910/01/L devuelve '01'.
    Si no puede, devuelve '00'.
    """
    try:
        partes = sku.split("/")
        if len(partes) >= 2:
            return partes[1].zfill(2)
    except:
        pass
    return "00"

def crear_carpeta_sku(sku_padre: str) -> str:
    ruta = os.path.join(OUTPUT_FOLDER, sku_padre)
    os.makedirs(ruta, exist_ok=True)
    return ruta

def descargar_imagen(url, ruta_destino):
    try:
        # Asegurar protocolo
        if url.startswith("//"):
            url = "https:" + url

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
            "Accept-Language": "es-ES,es;q=0.9",
            "Referer": "https://www.google.com/",
            "Connection": "keep-alive"
        }

        r = requests.get(url, headers=headers, timeout=15)

        if r.status_code == 200:
            with open(ruta_destino, "wb") as f:
                f.write(r.content)
            return True

        print(f"⚠️ Código HTTP inesperado: {r.status_code} → {url}")
        return False

    except Exception as e:
        print(f"❌ Error descargando {url}: {e}")
        return False



def main():
    # Leer CSVs
    df_faltantes = pd.read_csv(CSV_FALTANTES)
    df_db = pd.read_csv(CSV_DATABASE)

    # Normalizar columnas clave
    df_faltantes["SKU"] = df_faltantes["SKU"].astype(str)
    df_faltantes["SKU_PADRE"] = df_faltantes["SKU_PADRE"].astype(str).str.upper()

    df_db["parent_sku"] = df_db["parent_sku"].astype(str).str.upper()
    df_db["variation_image_url"] = df_db["variation_image_url"].astype(str)

    resultados = []

    for _, row in df_faltantes.iterrows():
        sku = row["SKU"]
        sku_padre = row["SKU_PADRE"].upper()
        color = extraer_color_de_sku(sku)

        print(f"\nProcesando SKU {sku} (PADRE {sku_padre}, COLOR {color})")

        # Filtrar en database todas las imágenes de ese parent_sku
        df_imgs = df_db[
            (df_db["parent_sku"] == sku_padre) &
            (df_db["variation_image_url"].str.len() > 5) &
            (~df_db["variation_image_url"].str.lower().str.contains("nan"))
        ]

        if df_imgs.empty:
            print(f"  ❌ No hay imágenes en database para {sku_padre}")
            resultados.append([sku, sku_padre, color, "SIN_IMAGENES_EN_DATABASE", "", ""])
            continue

        carpeta = crear_carpeta_sku(sku_padre)
        contador = 1

        for _, rimg in df_imgs.iterrows():
            url_img = rimg["variation_image_url"].strip()

            # Nombre final
            nombre = f"{sku_padre}_{color}_{contador}.jpg"
            ruta_destino = os.path.join(carpeta, nombre)

            # Si ya existe, no la volvemos a bajar
            if os.path.exists(ruta_destino):
                print(f"  ↺ Ya existe: {nombre}")
                resultados.append([sku, sku_padre, color, "YA_EXISTIA", nombre, url_img])
                contador += 1
                continue

            ok = descargar_imagen(url_img, ruta_destino)
            if ok:
                print(f"  ✔ Descargada: {nombre}")
                resultados.append([sku, sku_padre, color, "DESCARGADA", nombre, url_img])
                contador += 1
            else:
                print(f"  ❌ Error descargando: {url_img}")
                resultados.append([sku, sku_padre, color, "ERROR_DESCARGA", "", url_img])

        if contador == 1:
            # No se descargó nada
            resultados.append([sku, sku_padre, color, "NINGUNA_DESCARGADA", "", ""])

    df_out = pd.DataFrame(
        resultados,
        columns=["SKU", "SKU_PADRE", "COLOR", "ESTADO", "NOMBRE_IMAGEN", "URL_ORIGEN"]
    )
    df_out.to_csv("resultado_imagenes_desde_database.csv", index=False, encoding="utf-8-sig")

    print("\n✅ Proceso terminado.")
    print(f"Imágenes en: {os.path.abspath(OUTPUT_FOLDER)}")
    print("Log en: resultado_imagenes_desde_database.csv")

if __name__ == "__main__":
    main()
