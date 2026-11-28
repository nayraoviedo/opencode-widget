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


def corto(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
COLORES = {"input": "#4C9AFF", "output": "#36B37E", "reasoning": "#FFAB00"}
BG, CARD, FG, SUB = "#1E1F29", "#2A2C3A", "#F4F5F7", "#9AA0B4"


def gui(raiz):
    import tkinter as tk

    win = tk.Tk()
    win.title("OpenCode tokens")
    win.configure(bg=BG)
    win.attributes("-topmost", True)
    win.resizable(False, False)

    # Tarjetas HOY / SEMANA
    fila = tk.Frame(win, bg=BG)
    fila.pack(fill="x", padx=12, pady=(12, 6))
    tarjetas = {}
    for clave, titulo in (("hoy", "HOY"), ("semana", "SEMANA")):
        c = tk.Frame(fila, bg=CARD, padx=14, pady=10)
        c.pack(side="left", expand=True, fill="x", padx=4)
        tk.Label(c, text=titulo, bg=CARD, fg=SUB, font=("sans-serif", 9, "bold")).pack(anchor="w")
        num = tk.Label(c, text="-", bg=CARD, fg=FG, font=("sans-serif", 22, "bold"))
        num.pack(anchor="w")
        det = tk.Label(c, text="", bg=CARD, fg=SUB, font=("sans-serif", 8))
        det.pack(anchor="w")
        tarjetas[clave] = (num, det)

    # Gráfico de barras apiladas
    W, H = 400, 220
    lienzo = tk.Canvas(win, width=W, height=H, bg=CARD, highlightthickness=0)
    lienzo.pack(padx=16, pady=6)

    # Leyenda
    ley = tk.Frame(win, bg=BG)
    ley.pack(pady=(0, 4))
    for k, color in COLORES.items():
        tk.Label(ley, text="\u25a0", fg=color, bg=BG).pack(side="left")
        tk.Label(ley, text=k, fg=SUB, bg=BG, font=("sans-serif", 8)).pack(side="left", padx=(2, 10))
    pie = tk.Label(win, text="", bg=BG, fg=SUB, font=("sans-serif", 8))
    pie.pack(pady=(0, 8))

    def dibujar(por_dia):
        lienzo.delete("all")
        hoy = datetime.now().date()
        dias = [hoy - timedelta(days=i) for i in range(6, -1, -1)]
        vacio = dict.fromkeys(CAMPOS, 0)
        datos = [por_dia.get(d, vacio) for d in dias]
        maximo = max([total(d) for d in datos] + [1])
        izq, der, arr, aba = 14, 14, 26, 28
        ancho_col = (W - izq - der) / 7
        alto = H - arr - aba
        for i, (dia, d) in enumerate(zip(dias, datos)):
            x0 = izq + i * ancho_col + 8
            x1 = izq + (i + 1) * ancho_col - 8
            y = H - aba
            for k, color in COLORES.items():
                h = d[k] / maximo * alto
                if h > 0:
                    lienzo.create_rectangle(x0, y - h, x1, y, fill=color, outline="")
                    y -= h
            t = total(d)
            lienzo.create_text((x0 + x1) / 2, y - 8, text=corto(t) if t else "", fill=FG, font=("sans-serif", 8))
            etiqueta = DIAS[dia.weekday()]
            es_hoy = dia == hoy
            lienzo.create_text((x0 + x1) / 2, H - 14, text=etiqueta,
                               fill=FG if es_hoy else SUB,
                               font=("sans-serif", 9, "bold" if es_hoy else "normal"))
        lienzo.create_line(izq, H - aba, W - der, H - aba, fill=SUB)

    def refrescar():
        por_dia = calcular(raiz)
        hoy, lunes, dia_hoy, semana = resumen(por_dia)
        for clave, d in (("hoy", dia_hoy), ("semana", semana)):
            num, det = tarjetas[clave]
            num.config(text=f"{total(d):,}".replace(",", "."))
            det.config(text=f"in {corto(d['input'])} · out {corto(d['output'])} · reas {corto(d['reasoning'])}")
        dibujar(por_dia)
        pie.config(text=f"Actualizado {datetime.now():%H:%M:%S}  ·  {raiz}")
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
