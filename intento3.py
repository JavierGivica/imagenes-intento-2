import os
import time
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

CSV_FALTANTES = "2-skus-sin-imagenes.csv"
CSV_DATABASE = "database.csv"
OUTPUT_FOLDER = "./imagenes/"
REINICIO_CADA = 20  # reiniciar Selenium cada X imágenes
# Requisitos: pip install pillow
# webcolors es opcional y mejora el reconocimiento de nombres de color (pip install webcolors)

def extraer_color_de_sku(sku):
    try:
        return sku.split("/")[1].zfill(2)
    except:
        return "00"

def crear_carpeta(sku_padre):
    ruta = os.path.join(OUTPUT_FOLDER, sku_padre)
    os.makedirs(ruta, exist_ok=True)
    return ruta

from selenium.webdriver.common.by import By



def descargar_con_selenium(driver, url, ruta_destino):
    try:
        driver.get(url)
        time.sleep(2)

        # Obtener todas las imágenes de la página
        imgs = driver.find_elements(By.TAG_NAME, "img")

        if not imgs:
            print("❌ No se encontraron imágenes en la página")
            return False

        # 1. Intentar encontrar la imagen cuyo src coincide con la URL original
        for img in imgs:
            src = img.get_attribute("src")
            if src and url.split("/")[-1] in src:
                img_data = img.screenshot_as_png
                with open(ruta_destino, "wb") as f:
                    f.write(img_data)
                return True

        # 2. Si no coincide ninguna, elegir la imagen más grande (la real)
        biggest = None
        biggest_area = 0

        for img in imgs:
            try:
                size = img.size
                area = size["width"] * size["height"]
                if area > biggest_area:
                    biggest_area = area
                    biggest = img
            except:
                pass

        if biggest:
            img_data = biggest.screenshot_as_png
            with open(ruta_destino, "wb") as f:
                f.write(img_data)
            return True

        print("❌ No se pudo identificar la imagen principal")
        return False

    except Exception as e:
        print(f"❌ Error Selenium: {e}")
        return False

def main():
    df_faltantes = pd.read_csv(CSV_FALTANTES)
    df_db = pd.read_csv(CSV_DATABASE)

    df_faltantes["SKU"] = df_faltantes["SKU"].astype(str)
    df_faltantes["SKU_PADRE"] = df_faltantes["SKU_PADRE"].astype(str).str.upper()
    df_db["parent_sku"] = df_db["parent_sku"].astype(str).str.upper()
    df_db["variation_image_url"] = df_db["variation_image_url"].astype(str)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()))
    resultados = []

    for _, row in df_faltantes.iterrows():
        sku = row["SKU"]
        sku_padre = row["SKU_PADRE"]
        color = extraer_color_de_sku(sku)

        print(f"\nProcesando {sku} (PADRE {sku_padre}, COLOR {color})")

        df_imgs = df_db[
            (df_db["parent_sku"] == sku_padre) &
            (df_db["variation_image_url"].str.len() > 5)
        ]

        if df_imgs.empty:
            print(f"  ❌ No hay imágenes en database para {sku_padre}")
            resultados.append([sku, sku_padre, color, "SIN_IMAGENES", "", ""])
            continue

        carpeta = crear_carpeta(sku_padre)
        contador = 1

        for _, rimg in df_imgs.iterrows():
            url_img = rimg["variation_image_url"].strip()
            nombre = f"{sku_padre}_{color}_{contador}.jpg"
            ruta_destino = os.path.join(carpeta, nombre)

            if os.path.exists(ruta_destino):
                print(f"  ↺ Ya existe: {nombre}")
                resultados.append([sku, sku_padre, color, "YA_EXISTIA", nombre, url_img])
                contador += 1
                continue

            ok = descargar_con_selenium(driver, url_img, ruta_destino)
            if ok:
                print(f"  ✔ Descargada: {nombre}")
                resultados.append([sku, sku_padre, color, "DESCARGADA", nombre, url_img])
                contador += 1
            else:
                print(f"  ❌ Falló: {url_img}")
                resultados.append([sku, sku_padre, color, "ERROR_SELENIUM", "", url_img])

    driver.quit()

    df_out = pd.DataFrame(
        resultados,
        columns=["SKU", "SKU_PADRE", "COLOR", "ESTADO", "NOMBRE_IMAGEN", "URL_ORIGEN"]
    )
    df_out.to_csv("resultado_selenium.csv", index=False, encoding="utf-8-sig")

    print("\n✅ Proceso terminado. Imágenes en ./imagenes/")
    print("📄 Log en resultado_selenium.csv")

if __name__ == "__main__":
    main()
