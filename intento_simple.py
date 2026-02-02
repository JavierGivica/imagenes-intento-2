import os
import re
import csv
import time
from urllib import request, parse, error

CSV_FALTANTES = "2-skus-sin-imagenes.csv"
CSV_DATABASE = "database.csv"
OUTPUT_FOLDER = "./imagenes/"
RESULT_CSV = "resultado_simple.csv"

# Mapa mínimo de colores -> códigos (añade más si hace falta)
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

# Expresiones útiles
RE_COLOR_HEX = re.compile(r"#([0-9a-fA-F]{3,8})")
RE_RGB = re.compile(r"rgba?\s*\((\d+),\s*(\d+),\s*(\d+)")
RE_IMG_SRC = re.compile(r'<img[^>]+src=[\"\']([^\"\']+)[\"\']', re.I)


def ensure_folder(path):
    os.makedirs(path, exist_ok=True)


def read_csv_rows(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def fetch_url(url, timeout=15):
    req = request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get('Content-Type', '')
            data = resp.read()
            return content_type, data
    except error.HTTPError as e:
        print(f"HTTP Error {e.code} for {url}")
    except error.URLError as e:
        print(f"URL Error {e.reason} for {url}")
    except Exception as e:
        print(f"Error fetching {url}: {e}")
    return None, None


def extract_color_candidates_from_html(html_text):
    text = html_text.lower()
    candidates = []

    # buscar atributos comunes (data-color, title, aria-label, alt)
    for attr in ['data-color', 'data-value', 'data-swatch', 'data-variant', 'data-name', 'title', 'aria-label', 'alt']:
        for m in re.finditer(rf'{attr}=\"([^\"]+)\"', html_text, re.I):
            v = m.group(1).strip().lower()
            if v:
                candidates.append(v)

    # buscar inline styles con background-color
    for m in re.finditer(r'background-color\s*:\s*([^;"\']+)', html_text, re.I):
        v = m.group(1).strip()
        candidates.append(v.lower())

    # buscar hex codes
    for m in RE_COLOR_HEX.finditer(html_text):
        candidates.append('#' + m.group(1).lower())

    # buscar rgb(...) patterns
    for m in RE_RGB.finditer(html_text):
        r, g, b = map(int, m.groups())
        candidates.append(f'rgb({r},{g},{b})')

    # buscar nombres de color en el texto (palabras comunes)
    words = set(re.findall(r"[a-zA-Z]+", text))
    for w in words:
        if w in COLOR_CODE_MAP:
            candidates.append(w)

    # limpiar y devolver únicos en orden
    seen = set()
    out = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def parse_color_from_filename(url):
    # intenta extraer nombre o código desde el filename
    u = parse.urlparse(url)
    name = os.path.basename(u.path)
    name = name.split('?')[0]
    parts = re.split(r'[_\-\.]+', name)
    # buscar segmento con 2 dígitos (código) o palabra de color
    for p in parts:
        if re.fullmatch(r'\d{2}', p):
            return p
        lp = p.lower()
        if lp in COLOR_CODE_MAP:
            return COLOR_CODE_MAP[lp]
    return None


def map_candidate_to_code(cand):
    if not cand:
        return None
    cand = cand.strip().lower()
    # hex
    hx = RE_COLOR_HEX.search(cand)
    if hx:
        # no intentamos proximidad sofisticada aquí, intenta mapear con una heurística mínima
        h = '#' + hx.group(1).lower()
        # comprobar si hex coincide exactamente con algún representante simple
        for code, rep in COLOR_CODE_MAP.items():
            # code keys are names; skip
            pass
        # fallback: intentar detectar nombre por presencia de palabra
    # nombres
    if cand in COLOR_CODE_MAP:
        return COLOR_CODE_MAP[cand]
    # rgb
    m = RE_RGB.search(cand)
    if m:
        # intentar asociar por componente predominante
        r, g, b = map(int, m.groups())
        if r > g and r > b:
            return '03'  # rojo
        if b > r and b > g:
            return '02'  # azul
        if g > r and g > b:
            return '11'  # verde
    # si tiene palabras
    for name, code in COLOR_CODE_MAP.items():
        if name in cand:
            return code
    return None


# Lista de códigos que intentaremos descubrir (basada en tu lista)
COLOR_CODE_LIST = ['01','02','03','04','05','06','07','09','10','11','12','13','15','16','17','18','19']
MAX_VARIANTS_PER_COLOR = 4  # cuántas imágenes por color intentar (1..N)


def get_existing_counters(carpeta, sku_padre):
    counters = {}
    try:
        files = os.listdir(carpeta)
    except Exception:
        return counters
    pattern = re.compile(rf'^{re.escape(sku_padre)}_(\d{{2}})_(\d+)\.jpg$', re.IGNORECASE)
    for f in files:
        m = pattern.match(f)
        if m:
            code = m.group(1)
            num = int(m.group(2))
            key = (sku_padre, code)
            counters[key] = max(counters.get(key, 0), num)
    return counters


def discover_variants_in_directory(example_url, sku_padre, carpeta, counters, resultados, max_per_color=MAX_VARIANTS_PER_COLOR):
    """Intenta construir URLs del mismo directorio cambiando el código de color y número.
    Descarga y guarda cualquier imagen encontrada con su nombre original.

    Para cada color prueba 1,2,3,... hasta que una búsqueda no devuelva imagen (se detiene en el primer hueco).
    """
    try:
        base = example_url.rsplit('/', 1)[0] + '/'
    except Exception:
        return

    MAX_SCAN_PER_COLOR = 100  # to avoid accidental infinite loops

    for code in COLOR_CODE_LIST:
        n = 1
        while n <= MAX_SCAN_PER_COLOR:
            fname = f"{sku_padre}_{code}_{n}.jpg"
            dest = os.path.join(carpeta, fname)
            if os.path.exists(dest):
                # actualizar contador si ya existe
                key = (sku_padre, code)
                counters[key] = max(counters.get(key, 0), n)
                print(f"  → Ya existe localmente: {fname}")
                n += 1
                continue

            url = base + fname
            print(f"  Buscando variante: {url}")
            ctype, data = fetch_url(url)
            if ctype and 'image' in ctype and data:
                ok = download_bytes_to_file(data, dest)
                if ok:
                    print(f"    ✔ Encontrada y guardada: {fname}")
                    resultados.append(['', sku_padre, code, 'DESCUBIERTO', fname, url])
                    key = (sku_padre, code)
                    counters[key] = max(counters.get(key, 0), n)
                    n += 1
                    continue
                else:
                    # problema guardando, detener búsqueda
                    print(f"    ❌ Falló guardado: {fname}")
                    break
            else:
                # no hay imagen para este número: detener búsqueda de este color
                print(f"    — No existe: {fname}. Parando para color {code}.")
                break
            time.sleep(0.1)  # pequeña espera




def download_bytes_to_file(bts, path):
    try:
        with open(path, 'wb') as f:
            f.write(bts)
        return True
    except Exception as e:
        print(f"Error guardando archivo {path}: {e}")
    return False


def main():
    ensure_folder(OUTPUT_FOLDER)
    faltantes = read_csv_rows(CSV_FALTANTES)
    db = read_csv_rows(CSV_DATABASE)

    # index db by parent_sku
    db_index = {}
    for r in db:
        parent = r.get('parent_sku','').strip().upper()
        url = r.get('variation_image_url','').strip()
        if len(url) > 5:
            db_index.setdefault(parent, []).append(url)

    resultados = []

    for row in faltantes:
        sku = row.get('SKU','').strip()
        sku_padre = row.get('SKU_PADRE','').strip().upper()
        sku_color = None
        try:
            sku_color = sku.split('/')[1].zfill(2)
        except Exception:
            sku_color = '00'

        urls = db_index.get(sku_padre, [])
        if not urls:
            resultados.append([sku, sku_padre, sku_color, 'SIN_IMAGENES', '', ''])
            continue

        carpeta = os.path.join(OUTPUT_FOLDER, sku_padre)
        ensure_folder(carpeta)
        counters = get_existing_counters(carpeta, sku_padre)

        for url_img in urls:
            print(f"Procesando URL: {url_img}")
            content_type, data = fetch_url(url_img)
            detected_code = None
            source_filename = None

            # intentar obtener nombre de archivo desde la URL original
            try:
                u = parse.urlparse(url_img)
                candidate_name = os.path.basename(u.path).split('?')[0]
                if candidate_name and candidate_name.lower().endswith(('.jpg', '.jpeg', '.png')):
                    source_filename = candidate_name
            except Exception:
                source_filename = None

            if content_type and 'image' in content_type:
                # intentar extraer código desde filename
                detected_code = parse_color_from_filename(url_img)
                # si tenemos un filename desde URL y aún no tenemos code, intentar extraerlo
                if source_filename and not detected_code:
                    detected_code = parse_color_from_filename(source_filename)
            else:
                # si no es imagen, intentar analizar HTML
                if data:
                    html = data.decode('utf-8', errors='ignore')
                    # extraer candidatos
                    candidates = extract_color_candidates_from_html(html)
                    for c in candidates:
                        detected_code = map_candidate_to_code(c)
                        if detected_code:
                            break
                    # si no hay detectado, intentar buscar src de img en HTML
                    if not detected_code:
                        match = RE_IMG_SRC.search(html)
                        if match:
                            img_src = parse.urljoin(url_img, match.group(1))
                            # intentar extraer código del nombre
                            detected_code = parse_color_from_filename(img_src)
                            # si encontramos imagen real, descargarla
                            ctype2, data2 = fetch_url(img_src)
                            if ctype2 and 'image' in ctype2 and data2:
                                data = data2
                                content_type = ctype2
                                # preferir el nombre del src de la imagen encontrada
                                try:
                                    u2 = parse.urlparse(img_src)
                                    candidate_name2 = os.path.basename(u2.path).split('?')[0]
                                    if candidate_name2 and candidate_name2.lower().endswith(('.jpg', '.jpeg', '.png')):
                                        source_filename = candidate_name2
                                except Exception:
                                    pass

            # Si hay nombre de archivo en la URL y disponemos de bytes de imagen, úsalo tal cual
            if source_filename and data and content_type and 'image' in content_type:
                nombre = source_filename
                ruta_destino = os.path.join(carpeta, nombre)

                if os.path.exists(ruta_destino):
                    print(f"  ↺ Ya existe: {nombre}")
                    # intentar extraer código del nombre para reportar
                    code_from_name = parse_color_from_filename(nombre) or (sku_color or '00')
                    resultados.append([sku, sku_padre, str(code_from_name).zfill(2), 'YA_EXISTIA', nombre, url_img])
                    # actualizar counters si el nombre tiene número
                    m = re.match(rf'^{re.escape(sku_padre)}_(\d{{2}})_(\d+)\.jpg$', nombre, re.IGNORECASE)
                    if m:
                        key = (sku_padre, m.group(1))
                        counters[key] = max(counters.get(key, 0), int(m.group(2)))
                    continue

                ok = download_bytes_to_file(data, ruta_destino)
                if ok:
                    print(f"  ✔ Descargada: {nombre}")
                    code_from_name = parse_color_from_filename(nombre) or (sku_color or '00')
                    resultados.append([sku, sku_padre, str(code_from_name).zfill(2), 'DESCARGADA', nombre, url_img])
                    # actualizar counters si el nombre tiene número
                    m = re.match(rf'^{re.escape(sku_padre)}_(\d{{2}})_(\d+)\.jpg$', nombre, re.IGNORECASE)
                    if m:
                        key = (sku_padre, m.group(1))
                        counters[key] = max(counters.get(key, 0), int(m.group(2)))
                    continue

            # Si no tenemos nombre directo, usar el esquema antiguo con contador por color
            if not detected_code:
                detected_code = sku_color or '00'
            detected_code = str(detected_code).zfill(2)

            key = (sku_padre, detected_code)
            contador = counters.get(key, 0) + 1
            nombre = f"{sku_padre}_{detected_code}_{contador}.jpg"
            ruta_destino = os.path.join(carpeta, nombre)

            if os.path.exists(ruta_destino):
                print(f"  ↺ Ya existe: {nombre}")
                resultados.append([sku, sku_padre, detected_code, 'YA_EXISTIA', nombre, url_img])
                counters[key] = contador
                continue

            # si tenemos bytes de imagen, guardarlos
            if data and content_type and 'image' in content_type:
                ok = download_bytes_to_file(data, ruta_destino)
                if ok:
                    print(f"  ✔ Descargada: {nombre}")
                    resultados.append([sku, sku_padre, detected_code, 'DESCARGADA', nombre, url_img])
                    counters[key] = contador
                    continue

            print(f"  ❌ No se pudo descargar la imagen: {url_img}")
            resultados.append([sku, sku_padre, detected_code, 'ERROR', '', url_img])
            # pequeña espera para no forzar el servidor
            time.sleep(0.5)

        # Intentar descubrir variantes en el mismo directorio si no existen colores conocidos
        has_known = any((sku_padre, code) in counters for code in COLOR_CODE_LIST)
        if not has_known and urls:
            print(f"Buscando variantes en el directorio de {urls[0]}")
            discover_variants_in_directory(urls[0], sku_padre, carpeta, counters, resultados, max_per_color=3)

    # guardar CSV de resultados
    with open(RESULT_CSV, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['SKU','SKU_PADRE','COLOR','ESTADO','NOMBRE_IMAGEN','URL_ORIGEN'])
        writer.writerows(resultados)

    print('\nProceso terminado. Revisa resultados en', RESULT_CSV)


if __name__ == '__main__':
    main()
