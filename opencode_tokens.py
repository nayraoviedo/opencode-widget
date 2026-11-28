#!/usr/bin/env python3
"""opencode-widget: tokens de OpenCode por día y por semana.

Lee los datos locales de OpenCode (SQLite o JSON, según la versión) y suma
los tokens de cada mensaje del asistente.

Uso:
    python3 opencode_tokens.py            # resumen en terminal
    python3 opencode_tokens.py --watch    # se refresca cada 5 s
    python3 opencode_tokens.py --gui      # ventana pequeña (tkinter)
    python3 opencode_tokens.py --dir RUTA # carpeta de datos personalizada
"""
import argparse
import json
import os
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

CAMPOS = ("input", "output", "reasoning", "cache_read", "cache_write")


def carpeta_datos(custom=None):
    if custom:
        return Path(custom).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "opencode"


def normalizar(tokens):
    """Convierte el dict de tokens de OpenCode a un dict plano."""
    cache = tokens.get("cache") or {}
    return {
        "input": tokens.get("input", 0) or 0,
        "output": tokens.get("output", 0) or 0,
        "reasoning": tokens.get("reasoning", 0) or 0,
        "cache_read": cache.get("read", 0) or 0,
        "cache_write": cache.get("write", 0) or 0,
    }


def a_fecha(ms):
    return datetime.fromtimestamp(ms / 1000)


def leer_sqlite(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        for creado, data in con.execute("SELECT time_created, data FROM message"):
            try:
                d = json.loads(data)
            except (TypeError, ValueError):
                continue
            if d.get("tokens"):
                ts = (d.get("time") or {}).get("created") or creado
                yield a_fecha(ts), normalizar(d["tokens"])
    finally:
        con.close()


def leer_json(raiz):
    for f in raiz.glob("storage/message/*/*.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if d.get("tokens"):
            ts = (d.get("time") or {}).get("created")
            if ts:
                yield a_fecha(ts), normalizar(d["tokens"])


def leer_mensajes(raiz):
    db = raiz / "opencode.db"
    if db.exists():
        yield from leer_sqlite(db)
    yield from leer_json(raiz)


def calcular(raiz):
    por_dia = defaultdict(lambda: dict.fromkeys(CAMPOS, 0))
    for fecha, t in leer_mensajes(raiz):
        for k in CAMPOS:
            por_dia[fecha.date()][k] += t[k]
    return por_dia


def total(d, incluir_cache=False):
    campos = CAMPOS if incluir_cache else ("input", "output", "reasoning")
    return sum(d[k] for k in campos)


def resumen(por_dia):
    hoy = datetime.now().date()
    lunes = hoy - timedelta(days=hoy.weekday())
    semana = dict.fromkeys(CAMPOS, 0)
    for dia, d in por_dia.items():
        if dia >= lunes:
            for k in CAMPOS:
                semana[k] += d[k]
    dia_hoy = por_dia.get(hoy, dict.fromkeys(CAMPOS, 0))
    return hoy, lunes, dia_hoy, semana


def texto(raiz):
    por_dia = calcular(raiz)
    if not por_dia:
        return f"No encontré datos de OpenCode en {raiz}"
    hoy, lunes, dia_hoy, semana = resumen(por_dia)
    f = lambda n: f"{n:,}".replace(",", ".")
    lineas = [
        f"HOY ({hoy})",
        f"  tokens (in+out+reasoning): {f(total(dia_hoy))}",
        f"  in {f(dia_hoy['input'])} | out {f(dia_hoy['output'])} | "
        f"reasoning {f(dia_hoy['reasoning'])} | cache {f(dia_hoy['cache_read'] + dia_hoy['cache_write'])}",
        f"SEMANA (desde {lunes})",
        f"  tokens (in+out+reasoning): {f(total(semana))}",
        f"  in {f(semana['input'])} | out {f(semana['output'])} | "
        f"reasoning {f(semana['reasoning'])} | cache {f(semana['cache_read'] + semana['cache_write'])}",
        "",
        "Últimos 7 días:",
    ]
    for i in range(6, -1, -1):
        dia = hoy - timedelta(days=i)
        d = por_dia.get(dia, dict.fromkeys(CAMPOS, 0))
        lineas.append(f"  {dia}  {f(total(d)):>12}")
    return "\n".join(lineas)


def gui(raiz):
    import tkinter as tk

    win = tk.Tk()
    win.title("OpenCode tokens")
    win.attributes("-topmost", True)
    lbl = tk.Label(win, justify="left", font=("monospace", 10), padx=10, pady=8)
    lbl.pack()

    def refrescar():
        lbl.config(text=texto(raiz))
        win.after(5000, refrescar)

    refrescar()
    win.mainloop()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dir", help="carpeta de datos de OpenCode")
    ap.add_argument("--watch", action="store_true", help="refrescar cada 5 s")
    ap.add_argument("--gui", action="store_true", help="ventana tkinter")
    a = ap.parse_args()
    raiz = carpeta_datos(a.dir)

    if a.gui:
        gui(raiz)
    elif a.watch:
        while True:
            os.system("clear")
            print(texto(raiz))
            time.sleep(5)
    else:
        print(texto(raiz))


if __name__ == "__main__":
    main()
