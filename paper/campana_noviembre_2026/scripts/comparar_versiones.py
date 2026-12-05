"""
¿La versión nueva del servicio/rtldavis mide mejor? Comparación justa entre campañas.

La v1 (ago-sep) entrega lecturas de 1 min; la v2 (nov) promedios de 5 min. Promediar reduce el
error por sí solo, así que la v1 se re-agrega a 5 min (datos_derivados/agosep_5min) y ambas se
evalúan con el MISMO script. Se estima el IC 95 % del MAE por bootstrap (B = 5000) y la
probabilidad de que la v2 tenga menor MAE.
Uso: py -3.13 comparar_versiones.py
"""
import os
import sys

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
V1 = '../figuras_v2/comparacion_versiones/agosep_v1_a_5min'
V2 = sys.argv[1] if len(sys.argv) > 1 else '../figuras_v2/correlacion'          # pares de la v2
SALIDA = sys.argv[2] if len(sys.argv) > 2 else '../figuras_v2/comparacion_versiones'
B, rng = 5000, np.random.default_rng(42)

VARS = [('Temperatura (°C)', 'inst', 'Temp_C_Wifi', 'Temp_C'),
        ('Humedad relativa (%)', 'inst', 'Out Hum', 'Humedad_%'),
        ('Radiación solar (W/m²)', 'inst', 'Solar Rad.', 'Radiacion_W_m2'),
        ('Radiación solar (W/m²)', 'prom30', 'Solar Rad.', 'Radiacion_W_m2_avg'),
        ('Índice UV', 'inst', 'UV Index', 'Indice_UV'),
        ('Índice UV', 'prom30', 'UV Index', 'Indice_UV_avg')]


def errores(carpeta, metodo, cw, cs):
    f = 'pares_instantaneos.csv' if metodo == 'inst' else 'pares_promedio_30min.csv'
    p = pd.read_csv(os.path.join(carpeta, f))
    return np.abs(p[cs].values - p[cw].values)


def boot(e):
    idx = rng.integers(0, len(e), (B, len(e)))
    return e[idx].mean(axis=1)


filas = []
for nombre, met, cw, cs in VARS:
    e1, e2 = errores(V1, met, cw, cs), errores(V2, met, cw, cs)
    b1, b2 = boot(e1), boot(e2)
    filas.append({'Variable': nombre, 'Método': 'instantáneo' if met == 'inst' else 'promedio 30 min',
                  'MAE v1 (ago-sep, a 5 min)': e1.mean(), 'IC95 v1': f'{np.percentile(b1, 2.5):.3f}–{np.percentile(b1, 97.5):.3f}',
                  'MAE v2 (nov)': e2.mean(), 'IC95 v2': f'{np.percentile(b2, 2.5):.3f}–{np.percentile(b2, 97.5):.3f}',
                  'Cambio (%)': 100 * (e2.mean() - e1.mean()) / e1.mean(),
                  'P(v2 mejor)': (b2 < b1).mean()})
t = pd.DataFrame(filas)
os.makedirs(SALIDA, exist_ok=True)
t.round(4).to_csv(os.path.join(SALIDA, 'tabla_comparacion_versiones.csv'), index=False, encoding='utf-8-sig')
pd.set_option('display.width', 220)
print(t.round(3).to_string(index=False))
