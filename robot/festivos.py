"""Festivos de Colombia calculados desde la norma."""
import datetime as dt

L51 = "Ley 51 de 1983"
FIJOS = [(1, 1, "Año Nuevo"), (5, 1, "Día del Trabajo"), (7, 20, "Día de la Independencia"),
         (8, 7, "Batalla de Boyacá"), (12, 8, "Inmaculada Concepción"), (12, 25, "Navidad")]
AL_LUNES = [(1, 6, "Reyes Magos"), (3, 19, "San José"), (6, 29, "San Pedro y San Pablo"),
            (8, 15, "Asunción de la Virgen"), (10, 12, "Día de la Raza"),
            (11, 1, "Todos los Santos"), (11, 11, "Independencia de Cartagena")]
# dias desde el domingo de Pascua, ya trasladados al lunes cuando corresponde
PASCUA = [(-3, "Jueves Santo"), (-2, "Viernes Santo"), (43, "Ascensión del Señor"),
          (64, "Corpus Christi"), (71, "Sagrado Corazón")]


def domingo_pascua(a):
    """Algoritmo gregoriano anonimo (Meeus)."""
    g, c, r = a % 19, a // 100, a % 100
    h = (19 * g + c - c // 4 - (c - (c + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (c % 4) + 2 * (r // 4) - h - r % 4) % 7
    m = (g + 11 * h + 22 * k) // 451
    mes, dia = divmod(h + k - 7 * m + 114, 31)
    return dt.date(a, mes, dia + 1)


def al_lunes(f):
    return f + dt.timedelta(days=-f.weekday() % 7)


def filas_festivos(desde, hasta):
    filas = []
    for a in range(desde, hasta + 1):
        filas += [(dt.date(a, m, d), n, "FESTIVO", L51) for m, d, n in FIJOS]
        filas += [(al_lunes(dt.date(a, m, d)), n, "FESTIVO", L51) for m, d, n in AL_LUNES]
        p = domingo_pascua(a)
        filas += [(p + dt.timedelta(days=x), n, "FESTIVO", L51) for x, n in PASCUA]
        if a >= 2026:
            filas.append((al_lunes(dt.date(a, 7, 9)), "Virgen de Chiquinquirá", "FESTIVO",
                          "Ley 2578 de 2026"))
        abril = dt.date(a, 4, 1)
        viernes = abril + dt.timedelta(days=(4 - abril.weekday()) % 7 + 14)
        # CIVICO no es festivo de ley: FiscaEXT decide si lo cuenta como inhabil
        filas.append((viernes, "Día Cívico de la Paz con la Naturaleza", "CIVICO",
                      "Decreto 500 de 2024"))
    return [[f.isoformat(), *r] for f, *r in sorted(filas)]
