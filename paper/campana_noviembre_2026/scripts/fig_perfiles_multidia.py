"""
Figuras 3-8 (perfiles multi-día) con los datos nuevos del servicio SDR.
Igual que 'generar_figuras_multidia (1).py' del manuscrito, más:
  - rejilla de 1 min: los huecos sin registros quedan en blanco (no se unen con una recta)
  - registros congelados (receptor sin RF) excluidos y sombreados en gris claro
  - periodos sin registros (servicio apagado) sombreados con rayado
  - picos espurios (tramas corruptas) eliminados por control de calidad
Genera dos juegos:
  * Figure_3..8_*.pdf             -> tramo continuo más largo (comparable a los 6 días del manuscrito)
  * Figure_3..8_*_FullPeriod.pdf  -> periodo completo de los CSV
Uso:  py -3.13 fig_perfiles_multidia.py <carpeta_csv_sdr> <carpeta_salida>
      [--oficial=<download.csv WeatherLink>] [--version="Version 2"]
  --oficial : superpone en las Figuras 3-5 el archivo oficial de la consola ("Official archive")
  --version : nombre de la versión del receptor en las leyendas (p. ej. "Version 1" / "Version 2")
"""
import os
import sys

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Patch

from comun import (cargar_sdr, cargar_weatherlink, estilo, formatear_eje_fechas, leer_args, paso_min,
                   recortar, sdr_limpio)

estilo()
sys.stdout.reconfigure(encoding="utf-8")
POS, OP, DESDE, HASTA = leer_args(sys.argv)          # --desde / --hasta: ventana de análisis
CARPETA = POS[0] if len(POS) > 0 else '../../nuevos'
SALIDA = POS[1] if len(POS) > 1 else '../figuras'
os.makedirs(SALIDA, exist_ok=True)
VERSION = OP.get('version') if isinstance(OP.get('version'), str) else None
L_RAW = f'{VERSION} (raw)' if VERSION else 'Raw Data'
L_SUAV = f'{VERSION} (15-min moving average)' if VERSION else '15-min Moving Average'

# archivo oficial de la consola (30 min), mismas unidades que el SDR
OFI = None
if isinstance(OP.get('oficial'), str):
    _wl = cargar_weatherlink(OP['oficial'])
    OFI = pd.DataFrame({'Temp_C': _wl.Temp_C_Wifi.values, 'Humedad_%': _wl['Out Hum'].values},
                       index=_wl.Datetime)
    print(f'Archivo oficial: {len(OFI)} registros')

df, archivos = cargar_sdr(CARPETA)
if DESDE is not None or HASTA is not None:
    df = recortar(df, 'Fecha_Hora', DESDE, HASTA)
    print(f'Ventana de análisis: {DESDE} -> {HASTA}')
print(f'{len(archivos)} archivos, {len(df)} registros, {df.Fecha_Hora.min()} -> {df.Fecha_Hora.max()}')
print(f'Registros congelados excluidos: {df.congelado.sum()} ({100 * df.congelado.mean():.1f} %)')
limpio, picos = sdr_limpio(df)
print(f'Picos espurios eliminados (QC): {picos.sum().to_dict()}')

cols = ['Temp_C', 'Humedad_%', 'Radiacion_W_m2', 'Indice_UV']
PASO = int(round(paso_min(df)))          # 1 min (v1) o 5 min (v2)
RS = f'{PASO}min'
G = limpio[['Fecha_Hora'] + cols].set_index('Fecha_Hora').resample(RS).mean()
SUAV = G.rolling(max(1, round(15 / PASO)), center=True, min_periods=max(1, round(8 / PASO))).mean()          # media móvil 15 min

# --- clasificación de cada minuto: registrado? (servicio vivo) / válido? ---
reg = df.set_index('Fecha_Hora').resample(RS).size().reindex(G.index, fill_value=0) > 0  # filas escritas
reg = reg | reg.shift(1, fill_value=False) | reg.shift(-1, fill_value=False)  # jitter de segundos


def tramos(mascara, minimo=None):
    minimo = minimo or max(2, round(10 / PASO))
    b = (mascara != mascara.shift()).cumsum()
    return [(s.index[0], s.index[-1]) for _, s in mascara[mascara].groupby(b[mascara]) if len(s) >= minimo]


OFF = tramos(~reg)                         # sin registros: servicio apagado
FROZ = tramos(reg & G['Temp_C'].isna())    # registros, pero sin dato fresco
P_OFF = Patch(facecolor='white', edgecolor='0.55', hatch='///', label='Service offline')
P_FROZ = Patch(facecolor='0.85', edgecolor='none', label='Receiver without RF')

# tramo continuo más largo (cortes de servicio < 60 min se toleran)
largos = [(a, b) for a, b in OFF if (b - a) >= pd.Timedelta('60min')]
cortes = [G.index[0]] + [x for a, b in largos for x in (a, b)] + [G.index[-1]]
segmentos = list(zip(cortes[::2], cortes[1::2]))
INI, FIN = max(segmentos, key=lambda s: s[1] - s[0])
print(f'Tramo continuo principal: {INI} -> {FIN}  ({(FIN - INI).total_seconds() / 86400:.2f} días)')


def sombrear(ax, a, b):
    usados = set()
    for x, y in OFF:
        if y >= a and x <= b:
            ax.axvspan(x, y, facecolor='white', edgecolor='0.55', hatch='///', lw=0, zorder=0); usados.add('off')
    for x, y in FROZ:
        if y >= a and x <= b:
            ax.axvspan(x, y, color='0.85', lw=0, zorder=0); usados.add('froz')
    return ([P_OFF] if 'off' in usados else []) + ([P_FROZ] if 'froz' in usados else [])


def oficial(ax, col, a, b, label='Official archive (30 min)'):
    """Puntos del archivo oficial de la consola, solo para temperatura y humedad (Figuras 3-5)."""
    if OFI is None or col not in OFI:
        return []
    o = OFI.loc[a:b, col]
    return ax.plot(o.index, o.values, ls='none', marker='o', ms=3.5, mfc='white', mec='black',
                   mew=0.8, label=label, zorder=5)


def perfil(g, s, a, b, sufijo, col, ylabel, c_raw, c_suav, archivo, ylim=None, loc='best', alpha=0.6):
    fig, ax = plt.subplots(figsize=(14, 6))
    extra = sombrear(ax, a, b)
    ax.plot(g.index, g[col], label=L_RAW, color=c_raw, lw=1, alpha=alpha)
    ax.plot(s.index, s[col], label=L_SUAV, color=c_suav, lw=2.5)
    oficial(ax, col, a, b)
    ax.set_xlabel('Date and Time'); ax.set_ylabel(ylabel); ax.set_xlim(a, b)
    if ylim: ax.set_ylim(*ylim)
    ax.grid(True, linestyle='--', alpha=0.5)
    h, l = ax.get_legend_handles_labels()
    ax.legend(h + extra, l + [p.get_label() for p in extra], loc=loc, framealpha=0.95)
    formatear_eje_fechas(ax, fig, (b - a).total_seconds() / 86400)
    fig.tight_layout(); fig.savefig(os.path.join(SALIDA, archivo + sufijo + '.pdf'), bbox_inches='tight')
    plt.close(fig); print(' ->', archivo + sufijo + '.pdf')


def doble(g, s, a, b, sufijo, c1, c2, lab1, lab2, raw1, raw2, s1, s2, archivo, lim1=None, lim2=None):
    fig, ax1 = plt.subplots(figsize=(14, 6))
    extra = sombrear(ax1, a, b)
    ax1.set_xlabel('Date and Time'); ax1.set_ylabel(lab1, color=s1); ax1.set_xlim(a, b)
    ax1.plot(g.index, g[c1], color=raw1, lw=1, alpha=0.5)
    pre = f'{VERSION}: ' if VERSION else ''
    l1 = ax1.plot(s.index, s[c1], color=s1, lw=2.5, label=pre + lab1)
    o1 = oficial(ax1, c1, a, b)
    ax1.tick_params(axis='y', labelcolor=s1); ax1.grid(True, linestyle='--', alpha=0.5)
    if lim1: ax1.set_ylim(*lim1)
    ax2 = ax1.twinx()
    ax2.set_ylabel(lab2, color=s2)
    ax2.plot(g.index, g[c2], color=raw2, lw=1, alpha=0.5)
    l2 = ax2.plot(s.index, s[c2], color=s2, lw=2.5, label=pre + lab2)
    oficial(ax2, c2, a, b)
    ax2.tick_params(axis='y', labelcolor=s2)
    if lim2: ax2.set_ylim(*lim2)
    hs = l1 + l2 + o1 + extra
    ncol = len(hs) if len(hs) <= 3 else 2
    ax1.legend(hs, [h.get_label() for h in hs], loc='upper center', bbox_to_anchor=(0.5, -0.2), ncol=ncol)
    formatear_eje_fechas(ax1, fig, (b - a).total_seconds() / 86400)
    fig.tight_layout(); fig.savefig(os.path.join(SALIDA, archivo + sufijo + '.pdf'), bbox_inches='tight')
    plt.close(fig); print(' ->', archivo + sufijo + '.pdf')


def juego(a, b, sufijo):
    g, s = G.loc[a:b], SUAV.loc[a:b]
    k = (g, s, a, b, sufijo)
    perfil(*k, 'Temp_C', 'Temperature (°C)', 'lightcoral', 'darkred', 'Figure_3_Temperature_MultiDay')
    perfil(*k, 'Humedad_%', 'Relative Humidity (%)', 'lightskyblue', 'darkblue',
           'Figure_4_Humidity_MultiDay', ylim=(0, 105), loc='lower left', alpha=0.8)
    doble(*k, 'Temp_C', 'Humedad_%', 'Temperature (°C)', 'Relative Humidity (%)', 'lightcoral',
          'lightskyblue', 'darkred', 'darkblue', 'Figure_5_Temp_vs_Humidity_MultiDay', lim2=(0, 105))
    perfil(*k, 'Radiacion_W_m2', 'Solar Irradiance (W/m²)', 'gold', 'darkorange',
           'Figure_6_Solar_MultiDay', ylim=(0, None), loc='upper right', alpha=0.7)
    perfil(*k, 'Indice_UV', 'UV Index (UVI)', 'plum', 'indigo',
           'Figure_7_UV_MultiDay', ylim=(0, None), loc='upper right', alpha=0.7)
    doble(*k, 'Radiacion_W_m2', 'Indice_UV', 'Solar Irradiance (W/m²)', 'UV Index (UVI)', 'gold', 'plum',
          'darkorange', 'indigo', 'Figure_8_Solar_vs_UV_MultiDay', lim1=(0, None), lim2=(0, None))


if DESDE is not None or HASTA is not None:
    juego(G.index[0], G.index[-1], '')                 # la ventana elegida es el periodo de análisis
else:
    juego(INI, FIN, '')
    juego(G.index[0], G.index[-1], '_FullPeriod')

# Resumen diario (tabla para el texto del artículo)
diario = G.resample('1D').agg(['min', 'mean', 'max', 'count']).round(2)
diario = diario[diario[('Temp_C', 'count')] > 0]
diario.to_csv(os.path.join(SALIDA, 'tabla_resumen_diario_SDR.csv'))
print(diario[['Temp_C', 'Humedad_%']].to_string())
