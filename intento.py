import os
import time
import re
import requests
import pandas as pd
from bs4 import BeautifulSoup

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

# ============================
# CONFIGURACIÓN
# ============================

CSV_INPUT = "2-skus-sin-imagenes.csv"   # lo usamos como referencia de colores cuando se pueda
OUTPUT_FOLDER = "./imagenes/"
BASE_URL = "https://www.leone1947.com/en"

# ============================
# UTILIDADES
# ============================

def extraer_color_de_sku(sku):
    """
    Extrae el código de color del SKU del CSV.
    Ejemplo: ABX707/03/L → 03
    """
    try:
        return sku.split("/")[1]
    except:
        return None

def extraer_color_de_url(url):
    """
    Intenta extraer el color desde la URL de la imagen.
    Ejemplo: .../abx707_03_2.jpg → 03
    """
    # Busca patrones tipo _01_ , _02_ , _15_ etc.
    m = re.search(r"_([0-9]{2})_", url)
    if m:
        return m.group(1)
    return None

def crear_carpeta_sku(sku_padre):
    ruta = os.path.join(OUTPUT_FOLDER, sku_padre)
    os.makedirs(ruta, exist_ok=True)
    return ruta

def descargar_imagen(url, ruta_destino):
    try:
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            with open(ruta_destino, "wb") as f:
                f.write(r.content)
            return True
        return False
    except:
        return False

# ============================
# CARGAR COLORES DESDE CSV
# ============================

def cargar_colores_desde_csv(csv_path):
    """
    Crea un diccionario:
    colores_por_sku_padre[SKU_PADRE] = set([codigos_color])
    usando el CSV que nos diste.
    """
    if not os.path.exists(csv_path):
        return {}

    df = pd.read_csv(csv_path)
    colores_por_sku_padre = {}

    for _, row in df.iterrows():
        sku = str(row["SKU"])
        sku_padre = str(row["SKU_PADRE"])
        color = extraer_color_de_sku(sku)

        if not color:
            continue

        if sku_padre not in colores_por_sku_padre:
            colores_por_sku_padre[sku_padre] = set()
        colores_por_sku_padre[sku_padre].add(color)

    return colores_por_sku_padre

# ============================
# SCRAPING DE PRODUCTOS
# ============================

def obtener_urls_productos(driver):
    """
    Recorre las páginas de resultados de productos y devuelve todas las URLs de ficha.
    Solo productos, no blog ni historias.
    """
    urls = []
    page = 1

    while True:
        url = f"{BASE_URL}/catalogsearch/result/?q=&p={page}"
        driver.get(url)
        time.sleep(2)

        soup = BeautifulSoup(driver.page_source, "html.parser")
        productos = soup.select("a.product.photo.product-item-photo")

        if not productos:
            break  # no hay más páginas

        for p in productos:
            href = p.get("href")
            if href and href not in urls:
                urls.append(href)

        print(f"Página {page} → {len(productos)} productos")
        page += 1

    return urls

def extraer_sku_padre(soup):
    """
    Extrae el SKU de la ficha de producto.
    """
    sku_html = soup.select_one("div.product.attribute.sku span")
    if sku_html:
        return sku_html.text.strip().upper()
    return None

def extraer_imagenes_producto(soup):
    """
    Extrae todas las URLs de imágenes de un producto.
    """
    imgs = soup.select("img.fotorama__img")
    urls = []
    for img in imgs:
        src = img.get("src")
        if src and "placeholder" not in src:
            urls.append(src)
    return urls

# ============================
# PROGRAMA PRINCIPAL
# ============================

def main():
    print("Cargando referencia de colores desde CSV...")
    colores_por_sku_padre = cargar_colores_desde_csv(CSV_INPUT)
    print(f"SKU_PADRE con colores en CSV: {len(colores_por_sku_padre)}")

    print("Iniciando Chrome...")
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()))

    print("Obteniendo todas las URLs de productos...")
    urls_productos = obtener_urls_productos(driver)
    print(f"Total productos encontrados: {len(urls_productos)}")

    resultados = []

    for idx, url_producto in enumerate(urls_productos, start=1):
        print(f"\n[{idx}/{len(urls_productos)}] Procesando producto: {url_producto}")
        driver.get(url_producto)
        time.sleep(2)

        soup = BeautifulSoup(driver.page_source, "html.parser")

        sku_padre = extraer_sku_padre(soup)
        if not sku_padre:
            print("❌ No se pudo extraer SKU_PADRE, se salta.")
            continue

        print(f"SKU_PADRE: {sku_padre}")

        carpeta = crear_carpeta_sku(sku_padre)

        imagenes = extraer_imagenes_producto(soup)
        if not imagenes:
            print("❌ Sin imágenes en esta ficha.")
            resultados.append([sku_padre, "", "", "SIN_IMAGENES", url_producto])
            continue

        print(f"✔ {len(imagenes)} imágenes encontradas")

        # Colores conocidos desde CSV (si los hay)
        colores_csv = list(colores_por_sku_padre.get(sku_padre, []))

        for i, img_url in enumerate(imagenes, start=1):
            # 1) Intentar color desde URL
            color = extraer_color_de_url(img_url)

            # 2) Si no hay color en URL, usar el primero del CSV (si existe)
            if not color and colores_csv:
                color = colores_csv[0]

            # 3) Si sigue sin color, usar "00"
            if not color:
                color = "00"

            nombre = f"{sku_padre}_{color}_{i}.jpg"
            ruta_destino = os.path.join(carpeta, nombre)

            if os.path.exists(ruta_destino):
                print(f"   ↺ Ya existe, se omite: {nombre}")
                resultados.append([sku_padre, color, nombre, "YA_EXISTE", url_producto])
                continue

            ok = descargar_imagen(img_url, ruta_destino)

            if ok:
                print(f"   ✔ Guardada: {nombre}")
                resultados.append([sku_padre, color, nombre, "DESCARGADA", url_producto])
            else:
                print(f"   ❌ Error descargando: {img_url}")
                resultados.append([sku_padre, color, nombre, "ERROR_DESCARGA", url_producto])

    driver.quit()

    # Guardar CSV de resultados
    df_out = pd.DataFrame(
        resultados,
        columns=["SKU_PADRE", "COLOR", "NOMBRE_IMAGEN", "ESTADO", "URL_PRODUCTO"]
    )
    df_out.to_csv("resultado_catalogo_scraping.csv", index=False, encoding="utf-8-sig")

    print("\nProceso completado.")
    print("Resultados guardados en resultado_catalogo_scraping.csv")
    print(f"Imágenes guardadas en: {os.path.abspath(OUTPUT_FOLDER)}")

if __name__ == "__main__":
    main()
