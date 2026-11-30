# Tema del dia: toma lo que mas se busca en Google en Argentina (Google Trends)
# y, si es una noticia real que todavia no publicamos, arma UNA nota verificada
# con hasta dos fuentes, usando el mismo proceso de reescritura y controles
# del automatizador. Ante cualquier duda, no publica nada.
import sys, os, re, json, html, time
sys.path.insert(0, ".")
import requests
import automatizador as a

PUBLICAR = os.environ.get("PUBLICAR", "si") != "no"
RSS_TENDENCIAS = "https://trends.google.com/trending/rss?geo=AR"
PROHIBIDOS = re.compile(r"\b(quini|loto|quiniela|brinco|telekino|horoscopo|hor[oó]scopo|clima|pron[oó]stico|resultado[s]? de la loteria)\b", re.I)


def _tag(e):
    return e.tag.split("}")[-1]


def _num(t):
    d = re.sub(r"[^0-9]", "", t or "")
    return int(d) if d else 0


def tendencias():
    from xml.etree import ElementTree as ET
    r = requests.get(RSS_TENDENCIAS, headers=a.HEADERS, timeout=20)
    root = ET.fromstring(r.content)
    out = []
    for it in root.iter():
        if _tag(it) != "item":
            continue
        tema, trafico, notas = "", 0, []
        for c in it:
            n = _tag(c)
            if n == "title":
                tema = (c.text or "").strip()
            elif n == "approx_traffic":
                trafico = _num(c.text)
            elif n == "news_item":
                d = {_tag(x): html.unescape((x.text or "").strip()) for x in c}
                if d.get("news_item_url", "").startswith("http"):
                    notas.append({"titulo": d.get("news_item_title", ""), "url": d["news_item_url"],
                                  "medio": d.get("news_item_source", "")})
        if tema and notas and not PROHIBIDOS.search(a._sin_tildes(tema)):
            out.append({"tema": tema, "trafico": trafico, "notas": notas})
    out.sort(key=lambda x: -x["trafico"])
    return out[:12]


def elegir(temas, recientes):
    lista = []
    for i, t in enumerate(temas, 1):
        ns = "\n".join(f"   {j}. {n['titulo']} ({n['medio']})" for j, n in enumerate(t["notas"], 1))
        lista.append(f"{i}. TEMA: {t['tema']} (búsquedas: {t['trafico']}+)\n{ns}")
    ya = "\n".join(f"- {x}" for x in recientes) or "(ninguno)"
    prompt = f"""Sos editor de un diario argentino de noticias generales. Estos son los temas más buscados hoy en Google en Argentina,
con las notas de medios que hablan de cada uno:

{chr(10).join(lista)}

Títulos que el diario YA publicó en las últimas horas:
{ya}

Elegí UN tema para publicar una nota, el de MÁS búsquedas que cumpla TODO esto:
- Es una noticia real y concreta (un hecho), de interés para lectores argentinos.
- NO es: cotización del dólar, resultados de loterías, horóscopo, clima, ni un partido en vivo sin hecho noticioso.
- NO es el mismo hecho que alguno de los títulos ya publicados.
- Tiene al menos una nota de un medio serio que cuente el hecho.
Indicá además la sección: politica, economia, deportes u otra.
Y elegí hasta DOS notas de esa lista que cuenten EXACTAMENTE el mismo hecho (la más completa primero).

Respondé SOLO un JSON, sin nada más:
{{"tema": número o 0 si ninguno sirve, "seccion": "politica|economia|deportes|otra", "notas": [números de nota]}}"""
    resp = a.cliente_anthropic.messages.create(model="claude-sonnet-4-6", max_tokens=200,
                                               messages=[{"role": "user", "content": prompt}])
    m = re.search(r"\{.*\}", resp.content[0].text, re.S)
    return json.loads(m.group(0)) if m else {"tema": 0}


def main():
    temas = tendencias()
    print(f"Tendencias leídas: {len(temas)}")
    for t in temas:
        print(f"  - {t['tema']} ({t['trafico']}+): {len(t['notas'])} notas")
    if not temas:
        print("Sin tendencias. No se publica nada.")
        return
    recientes = a.titulos_recientes()
    eleccion = elegir(temas, recientes)
    print("Elección:", eleccion)
    i = int(eleccion.get("tema") or 0)
    if not 1 <= i <= len(temas):
        print("Ningún tema sirve hoy. No se publica nada.")
        return
    tema = temas[i - 1]
    notas = []
    for j in eleccion.get("notas", [])[:2]:
        try:
            n_src = tema["notas"][int(j) - 1]
        except Exception:
            continue
        n = a.extraer_nota_infobae(n_src["url"])
        if n and n.get("titulo_original") and len(n.get("cuerpo_original", "")) > 500:
            print(f"Fuente OK: {n['titulo_original']} ({n_src['medio']}, {len(n['cuerpo_original'])} caracteres)")
            notas.append(n)
        else:
            print(f"Fuente sin texto suficiente: {n_src['url']}")
    if not notas:
        print("No se pudo leer ninguna fuente. No se publica nada.")
        return
    nota = a.combinar_fuentes(notas[0], notas[1]) if len(notas) > 1 else notas[0]
    if not nota.get("img_url"):
        nota["img_url"] = next((n.get("img_url") for n in notas if n.get("img_url")), None)
    if not nota.get("img_url"):
        print("Sin foto en las fuentes. No se publica.")
        return
    if a.es_nota_cotizacion_dolar(nota["titulo_original"], nota.get("bajada_original", "")):
        print("Es nota de cotización del dólar. No se publica.")
        return
    if a.ya_cubierta(nota, recientes):
        print("Ese hecho ya está publicado. No se repite.")
        return
    seccion = eleccion.get("seccion", "otra")
    orden, mt, mb = (1, 63, 170) if seccion == "politica" else ((5, 45, 84) if seccion == "deportes" else (4, 45, 84))
    r = a.reescribir_con_ia(nota, max_titulo=mt, max_bajada=mb)
    print(f"\n######## SECCION: {seccion} (orden {orden})")
    print(f"TITULO ({len(r['titulo'])}): {r['titulo']}")
    print(f"BAJADA ({len(r['bajada'])}): {r['bajada']}")
    print("TEXTO:\n" + r["texto"])
    print("######## FIN")
    if not PUBLICAR:
        print("PRUEBA OK (no se publicó nada)")
        return
    session = a.hacer_login()
    ruta = a.descargar_imagen(r.get("img_url"), f"tema_{int(time.time())}")
    if not ruta:
        print("No se pudo bajar la foto. No se publica.")
        return
    if a.publicar_nota(session, r, ruta, orden):
        print("PUBLICADA OK")
        a.registrar_publicada(nota.get("url"))
    else:
        raise SystemExit("No se pudo publicar")


if __name__ == "__main__":
    main()
