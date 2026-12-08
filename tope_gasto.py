"""
TOPE DE GASTO DIARIO DE LA API DE CLAUDE (pedido de Jorge, 8/12/2026).

Presupuesto total de las webs: USD 30 por mes (USD 1 por dia entre las dos).
Cada llamada a Claude suma su costo real (tokens usados x precio) en gasto_api.json.
Si el gasto del dia (hora de Argentina) ya llego al tope, el programa termina
prolijamente ANTES de llamar a Claude: lo ya publicado queda guardado y se sigue
al dia siguiente. Asi nunca se gasta de mas.
"""
import json, os, sys
from datetime import datetime, timedelta, timezone

TOPE_USD_DIA = float(os.environ.get("TOPE_USD_DIA", "0.50"))
ARCHIVO = os.environ.get("ARCHIVO_GASTO", "gasto_api.json")

# Precio en USD por millon de tokens: (entrada, salida)
PRECIOS = {
    "claude-haiku": (1.0, 5.0),
    "claude-sonnet": (3.0, 15.0),
    "claude-opus": (5.0, 25.0),
}


def _hoy():
    return (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d")


def _leer():
    try:
        with open(ARCHIVO, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    if d.get("fecha") != _hoy():
        historial = d.get("historial", {})
        if d.get("fecha"):
            historial[d["fecha"]] = round(d.get("usd", 0), 4)
        historial = dict(sorted(historial.items())[-60:])
        d = {"fecha": _hoy(), "usd": 0.0, "llamadas": 0, "historial": historial}
    return d


def _guardar(d):
    try:
        with open(ARCHIVO, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print(f"  Aviso: no se pudo guardar {ARCHIVO}: {e}")


def _costo(model, usage):
    ent, sal = (1.0, 5.0)
    for pref, p in PRECIOS.items():
        if str(model).startswith(pref):
            ent, sal = p
            break
    i = getattr(usage, "input_tokens", 0) or 0
    o = getattr(usage, "output_tokens", 0) or 0
    cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
    cr = getattr(usage, "cache_read_input_tokens", 0) or 0
    return (i * ent + cw * ent * 1.25 + cr * ent * 0.1 + o * sal) / 1_000_000


def gasto_de_hoy():
    return _leer()["usd"]


def _instalar():
    try:
        from anthropic.resources.messages import Messages
    except Exception:
        from anthropic.resources import Messages
    if getattr(Messages.create, "_con_tope", False):
        return
    original = Messages.create

    def create(self, *args, **kwargs):
        d = _leer()
        if d["usd"] >= TOPE_USD_DIA:
            print(f"\n>> TOPE DIARIO ALCANZADO: hoy ya se gastaron USD {d['usd']:.3f} "
                  f"(tope USD {TOPE_USD_DIA:.2f}). Se termina sin gastar mas; sigue mañana.")
            sys.exit(0)
        resp = original(self, *args, **kwargs)
        try:
            d = _leer()
            d["usd"] = round(d["usd"] + _costo(kwargs.get("model", ""), resp.usage), 6)
            d["llamadas"] = d.get("llamadas", 0) + 1
            _guardar(d)
        except Exception as e:
            print(f"  Aviso: no se pudo anotar el gasto: {e}")
        return resp

    create._con_tope = True
    Messages.create = create
    print(f">> Tope de gasto activo: USD {TOPE_USD_DIA:.2f} por dia. Gastado hoy: USD {_leer()['usd']:.3f}")


_instalar()
