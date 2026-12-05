"""
Correlación SDR (servicio propio) vs Davis oficial (exportación WeatherLink / WiFiLogger).
Reúne en un solo script lo que en el manuscrito estaba repartido en:
  generar_figura7_corregido.py  -> Supplementary_S1 (series T/HR)
  generar_figura8_corregido.py  -> Supplementary_S2 (series Solar/UV)
  generar_scatter_EN.py         -> Supplementary_S3 / S4 (dispersión 1:1)
  generar_bland_altman_EN.py    -> Figure_2 / Supplementary_S5 (Bland-Altman)
  generar_supplementary_s6_EN.py-> Supplementary_S6 (prueba de promediado 30 min) + tabla
  Generar_validacion_estadistica.py -> tabla_validacion_estadistica.csv

- Detecta automáticamente el periodo en común; si no hay traslape lo dice y termina.
- Corrige el desfase de reloj (barrido de lag sobre temperatura, como en el manuscrito).
- Con --filtrar excluye del SDR los registros congelados y los picos QC (recomendado
  para los datos nuevos). Sin --filtrar reproduce exactamente el método original.

Uso:
  py -3.13 correlacion_oficial.py <carpeta_csv_sdr> <archivo_oficial.csv> <salida> [--filtrar]
"""
import os
import sys

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from comun import (cargar_sdr, cargar_weatherlink, encontrar_desfase_minutos, estilo, leer_args, paso_min,
                   metricas, recortar, sdr_limpio)

sys.stdout.reconfigure(encoding='utf-8')
args, _op, DESDE, HASTA = leer_args(sys.argv)        # --desde / --hasta: ventana de análisis
FILTRAR = '--filtrar' in sys.argv
CARPETA = args[0] if len(args) > 0 else '../../nuevos'
OFICIAL = args[1] if len(args) > 1 else '../../nuevos/download.csv'
SALIDA = args[2] if len(args) > 2 else '../figuras/correlacion'
VENTANA = 30   # min, intervalo de archivo de la consola/WiFiLogger

# ============================================================================
# CARGA Y TRASLAPE
# ============================================================================
wl = cargar_weatherlink(OFICIAL)
sdr, _ = cargar_sdr(CARPETA)
if FILTRAR:
    sdr, picos = sdr_limpio(sdr)
VENTANA_USR = DESDE is not None or HASTA is not None
if VENTANA_USR:                                      # solo el tramo elegido (p. ej. días completos)
    sdr = recortar(sdr, 'Fecha_Hora', DESDE, HASTA)
    print(f'Ventana de análisis: {DESDE} -> {HASTA}')
print(f'Oficial: {wl.Datetime.min()} -> {wl.Datetime.max()}  ({len(wl)} registros)')
print(f'SDR    : {sdr.Fecha_Hora.min()} -> {sdr.Fecha_Hora.max()}  ({len(sdr)} registros)'
      + ('  [filtrado: congelados + QC]' if FILTRAR else ''))

if VENTANA_USR:
    # con ventana explícita, la oficial se recorta exactamente al tramo del SDR
    ini = max(wl.Datetime.min(), sdr.Fecha_Hora.min())
    fin = min(wl.Datetime.max(), sdr.Fecha_Hora.max())
else:
    # como en el manuscrito: la oficial se recorta a los días calendario cubiertos por el SDR
    ini = max(wl.Datetime.min(), sdr.Fecha_Hora.min().floor('D'))
    fin = min(wl.Datetime.max(), sdr.Fecha_Hora.max().ceil('D') - pd.Timedelta('1s'))
wl = wl[(wl.Datetime >= ini) & (wl.Datetime <= fin)]
if len(wl) < 10:
    print('\n*** NO HAY PERIODO EN COMÚN entre la Davis oficial y el SDR. ***')
    print('    Se necesita una exportación de WeatherLink que cubra las fechas de los historial_*.csv,')
    print('    o historial_*.csv del SDR que cubran las fechas de la exportación oficial.')
    sys.exit(2)
os.makedirs(SALIDA, exist_ok=True)

cols_wl = ['Temp_C_Wifi', 'Out Hum', 'Solar Rad.', 'UV Index']
cols_sdr = ['Temp_C', 'Humedad_%', 'Radiacion_W_m2', 'Indice_UV']
wl = wl.dropna(subset=cols_wl)
base = sdr.dropna(subset=['Temp_C'])
desfase = encontrar_desfase_minutos(wl.Datetime, wl.Temp_C_Wifi, base.Fecha_Hora, base.Temp_C)
print(f'Periodo común: {wl.Datetime.min()} -> {wl.Datetime.max()}  ({len(wl)} registros oficiales)')
print(f'Desfase de reloj detectado: {desfase} min (se suma al SDR)')
os.makedirs(SALIDA, exist_ok=True)
CURVA = encontrar_desfase_minutos.curva
CURVA.rename_axis('lag_min').to_csv(os.path.join(SALIDA, 'curva_desfase_reloj.csv'))
print('   MSE(T) en el mínimo y a ±15/±30 min: ' +
      ', '.join(f'{k:+d}: {CURVA.get(desfase + k, np.nan):.4f}' for k in [0, -30, -15, 15, 30]))
sdr['Fecha_Hora'] = sdr['Fecha_Hora'] + pd.Timedelta(minutes=desfase)

# ============================================================================
# EMPAREJAMIENTO: instantáneo (±5 min) y promedio 30 min hacia atrás (±2 min)
# ============================================================================
izq = wl[['Datetime'] + cols_wl]
inst = pd.merge_asof(izq, sdr[['Fecha_Hora'] + cols_sdr].dropna(), left_on='Datetime', right_on='Fecha_Hora',
                     direction='nearest', tolerance=pd.Timedelta('5min')).dropna()
PASO = paso_min(sdr)                       # 1 min (v1) o 5 min (v2)
MINP = max(2, int(15 / PASO))              # >= la mitad de la ventana de 30 min con datos
if PASO >= VENTANA:                        # el SDR ya entrega promedios de 30 min (como la consola)
    MINP = 1
    print('Nota: el SDR ya está promediado a 30 min; el método "30-min average" coincide con el directo.')
print(f'Paso de muestreo SDR: {PASO:.0f} min')
prom = (sdr.set_index('Fecha_Hora')[cols_sdr].rolling(f'{VENTANA}min', min_periods=MINP).mean()
        .add_suffix('_avg').reset_index())
avg = pd.merge_asof(izq, prom.dropna(), left_on='Datetime', right_on='Fecha_Hora',
                    direction='nearest', tolerance=pd.Timedelta('2min')).dropna()
print(f'Pares instantáneos: {len(inst)} | pares promedio {VENTANA} min: {len(avg)}')
inst.to_csv(os.path.join(SALIDA, 'pares_instantaneos.csv'), index=False)
avg.to_csv(os.path.join(SALIDA, f'pares_promedio_{VENTANA}min.csv'), index=False)
if len(inst) < 10:
    print('*** Muy pocos pares emparejados; revisar fechas/zonas horarias. ***'); sys.exit(3)

VARS = [('Temperature (°C)', 'Temp_C_Wifi', 'Temp_C', 'darkred'),
        ('Relative Humidity (%)', 'Out Hum', 'Humedad_%', 'darkblue'),
        ('Solar Radiation (W/m²)', 'Solar Rad.', 'Radiacion_W_m2', 'darkorange'),
        ('UV Index (UVI)', 'UV Index', 'Indice_UV', 'indigo')]
# Nombres que se ven en las figuras (nomenclatura del artículo SJST). Los de VARS se conservan
# en las tablas CSV para que comparar_versiones.py siga empatando v1 y v2.
TITULO = {'Solar Radiation (W/m²)': 'Solar Irradiance (W m$^{-2}$)'}
DEC = {'Temperature (°C)': (3, 2), 'Relative Humidity (%)': (3, 2),      # decimales (sesgo, LoA)
       'Solar Radiation (W/m²)': (2, 0), 'UV Index (UVI)': (3, 2)}
REC = 'Receiver'                  # el SDR propio
OFI_L = 'Official archive'        # archivo de 30 min de la consola (WeatherLink)
VER = _op.get('version') if isinstance(_op.get('version'), str) else REC   # p. ej. "Version 2"


def titulo(nombre):
    """'Solar Radiation (W/m²)' -> 'Solar Irradiance (W m$^{-2}$)', también con sufijos como ', 30-min average'."""
    for viejo, nuevo in TITULO.items():
        nombre = nombre.replace(viejo.split(' (')[0], nuevo.split(' (')[0]).replace('W/m²', 'W m$^{-2}$')
    return nombre

# ============================================================================
# TABLAS
# ============================================================================
filas = []
for nombre, cw, cs, _ in VARS:
    filas.append({'Variable': nombre, 'Metodo': 'instantaneous', **metricas(inst[cw], inst[cs])})
    filas.append({'Variable': nombre, 'Metodo': f'{VENTANA}-min average', **metricas(avg[cw], avg[cs + '_avg'])})
tabla = pd.DataFrame(filas)
tabla.to_csv(os.path.join(SALIDA, 'tabla_validacion_estadistica.csv'), index=False, float_format='%.5g')
pd.Series({'desfase_reloj_min': desfase, 'pares_inst': len(inst), 'pares_avg': len(avg),
           'inicio': wl.Datetime.min(), 'fin': wl.Datetime.max(), 'filtrado': FILTRAR}) \
    .to_csv(os.path.join(SALIDA, 'parametros_correlacion.csv'))
pd.set_option('display.width', 200)
print(tabla[['Variable', 'Metodo', 'MAE', 'RMSE', 'Bias', 'LoA_inf', 'LoA_sup', 'r', 'R2',
             'pendiente', 'intercepto', 'N']].round(4).to_string(index=False))


# ============================================================================
# FIGURAS
# ============================================================================
def guardar(fig, nombre):
    fig.tight_layout(); fig.savefig(os.path.join(SALIDA, nombre), bbox_inches='tight'); plt.close(fig)
    print(' ->', nombre)


def eje_fechas(ax, fig):
    dias = (wl.Datetime.max() - wl.Datetime.min()).days
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=12) if dias <= 6 else mdates.DayLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d\n%H:%M' if dias <= 6 else '%b %d'))
    fig.autofmt_xdate(rotation=0, ha='center')


def scatter_panel(ax, x, y, title, color):
    m = metricas(x, y)
    ax.scatter(x, y, s=10, alpha=0.35, color=color, edgecolor='none')
    lo, hi = min(np.min(x), np.min(y)), max(np.max(x), np.max(y)); mg = (hi - lo) * 0.05
    rng = [lo - mg, hi + mg]
    ax.plot(rng, rng, 'k--', lw=1.5, label='1:1 Line')
    ax.plot(rng, m['pendiente'] * np.array(rng) + m['intercepto'], color='black', lw=1.8, alpha=0.8,
            label='Regression')
    ax.set_xlim(rng); ax.set_ylim(rng)
    corta = title.split(',')[0].split(' (')[0]
    ax.set_xlabel(f'{titulo(corta)} — Official'); ax.set_ylabel(f'{titulo(corta)} — {REC}')
    ax.grid(True, linestyle=':', alpha=0.5)
    ax.text(0.05, 0.95, f"$r$ = {m['r']:.3f}\n$R^2$ = {m['R2']:.3f}\nslope = {m['pendiente']:.3f}\n"
                        f"intercept = {m['intercepto']:.2f}", transform=ax.transAxes, fontsize=11, va='top',
            bbox=dict(boxstyle='round', facecolor='white', alpha=0.85))
    ax.legend(loc='lower right', fontsize=9); ax.set_title(titulo(title), fontsize=13)


def ba_panel(ax, davis, sdr_, title, color):
    m = metricas(davis, sdr_)
    db, dl = next((v for k, v in DEC.items() if title.startswith(k.split(' (')[0])), (3, 3))
    media = (np.asarray(davis) + np.asarray(sdr_)) / 2; dif = np.asarray(sdr_) - np.asarray(davis)
    ax.scatter(media, dif, s=10, alpha=0.35, color=color, edgecolor='none')
    ax.axhline(m['Bias'], color='black', lw=1.8, label=f"Bias = {m['Bias']:.{db}f}")
    ax.axhline(m['LoA_sup'], color='firebrick', ls='--', lw=1.4, label=f"Upper LoA = {m['LoA_sup']:.{dl}f}")
    ax.axhline(m['LoA_inf'], color='firebrick', ls='--', lw=1.4, label=f"Lower LoA = {m['LoA_inf']:.{dl}f}")
    ax.set_xlabel(f"Mean ({REC}, Official) — {titulo(title.split(',')[0]).split(' (')[0]}", fontsize=13)
    ax.set_ylabel(f'Difference ({REC} $-$ Official)'); ax.grid(True, linestyle=':', alpha=0.5)
    ax.legend(loc='upper right', fontsize=9); ax.set_title(titulo(title), fontsize=13)


def cuatro(panel, archivo, promediado):
    estilo(label=18, ticks=15, legend=13)
    fig, axs = plt.subplots(2, 2, figsize=(12, 11))
    for ax, (nombre, cw, cs, color), i in zip(axs.flat, VARS, range(4)):
        if promediado and i >= 2:
            panel(ax, avg[cw], avg[cs + '_avg'], nombre.replace(')', f', {VENTANA}-min average)'), color)
        else:
            panel(ax, inst[cw], inst[cs], nombre, color)
    guardar(fig, archivo)


cuatro(scatter_panel, 'Supplementary_S3_Scatter_1to1.pdf', False)
cuatro(scatter_panel, 'Supplementary_S4_Scatter_1to1_Averaged.pdf', True)
cuatro(ba_panel, 'Figure_2_Bland_Altman.pdf', False)
cuatro(ba_panel, 'Supplementary_S5_Bland_Altman_Averaged.pdf', True)

# --- tramos sin dato SDR dentro del periodo común (>= 30 min), para sombrearlos ---
from matplotlib.patches import Patch
_g = (sdr.set_index('Fecha_Hora')['Temp_C'].resample(f'{PASO:.0f}min').mean()
      .reindex(pd.date_range(izq.Datetime.min().floor('h'), izq.Datetime.max(), freq=f'{PASO:.0f}min')))
_nan = _g.isna()
_b = (_nan != _nan.shift()).cumsum()
SIN_SDR = [(t.index[0], t.index[-1]) for _, t in _g[_nan].groupby(_b[_nan])
           if (t.index[-1] - t.index[0]) >= pd.Timedelta('30min')]
P_SIN = Patch(facecolor='0.88', edgecolor='none', label='No receiver data')


def sombrear_sin_sdr(ax):
    for a, b in SIN_SDR:
        ax.axvspan(a, b, color='0.88', lw=0, zorder=0)
    return [P_SIN] if SIN_SDR else []


def leyenda(ax, extra, **kw):
    h, l = ax.get_legend_handles_labels()
    ax.legend(h + extra, l + [p.get_label() for p in extra], framealpha=0.95, **kw)


estilo()
for archivo, pares in [('Supplementary_S1_Validation_Temp_Humidity_MultiDay.pdf', VARS[:2]),
                       ('Supplementary_S2_Validation_Solar_UV_MultiDay.pdf', VARS[2:])]:
    fig, axs = plt.subplots(2, 1, figsize=(12, 10), sharex=True)
    for ax, (nombre, cw, cs, color) in zip(axs, pares):
        extra = sombrear_sin_sdr(ax)
        # serie completa de la oficial (debajo); el SDR (encima) queda en NaN donde no hubo par
        serie = izq[['Datetime', cw]].merge(inst[['Datetime', cs]], on='Datetime', how='left')
        ax.plot(serie.Datetime, serie[cw], label=f'{OFI_L} ({VENTANA} min)', color='dimgray', ls='--', lw=1.5,
                marker='o', ms=3, zorder=2)
        ax.plot(serie.Datetime, serie[cs], label=f'{VER}', color=color, lw=2.2,
                alpha=0.85, zorder=3)
        ax.set_ylabel(titulo(nombre)); ax.grid(True, linestyle=':', alpha=0.6); leyenda(ax, extra, loc='best')
    axs[1].set_xlabel('Date and Time'); eje_fechas(axs[1], fig)
    guardar(fig, archivo)

estilo(label=18, ticks=15, legend=12)
fig, axs = plt.subplots(2, 1, figsize=(12, 10), sharex=True)
for ax, (nombre, cw, cs, color), claro in zip(axs, VARS[2:], ['lightsalmon', 'thistle']):
    # rejillas regulares para que los huecos queden en blanco (no se unen con rectas)
    s = (sdr.set_index('Fecha_Hora').loc[wl.Datetime.min():wl.Datetime.max(), cs]
         .resample(f'{PASO:.0f}min').mean())
    sa = izq[['Datetime']].merge(avg[['Datetime', cs + '_avg']], on='Datetime', how='left')
    extra = sombrear_sin_sdr(ax)
    ax.plot(s.index, s, color=claro, lw=1.0, alpha=0.6, label=f'{VER}: instantaneous', zorder=1)
    ax.plot(wl.Datetime, wl[cw], color='dimgray', ls='--', lw=1.3, marker='o', ms=2.5,
            label=f'{OFI_L} ({VENTANA} min)', zorder=2)
    ax.plot(sa.Datetime, sa[cs + '_avg'], color=color, lw=2.2, alpha=0.9,
            label=f'{VER}: {VENTANA}-min average (console method)', zorder=3)
    ax.set_ylabel(titulo(nombre)); ax.grid(True, linestyle=':', alpha=0.5)
    leyenda(ax, extra, loc='upper right', fontsize=10)
axs[1].set_xlabel('Date and Time'); eje_fechas(axs[1], fig)
guardar(fig, 'Supplementary_S6_Davis_Averaging_Validation.pdf')

# ============================================================================
# EXTRA: viento, ráfaga, punto de rocío y efecto de la resolución de 1 °F
# ============================================================================
def rocio_magnus(t, hr):
    a, b = 17.62, 243.12
    g = np.log(np.clip(hr, 1, 100) / 100) + a * t / (b + t)
    return b * g / (a - g)


MPH = 1.609344
ext = wl[['Datetime', 'Temp_C_Wifi', 'Out Hum', 'Wind Speed', 'Hi Speed']].copy()
ext['Viento_D'] = ext['Wind Speed'] * MPH                 # promedio del periodo de archivo
ext['Rafaga_D'] = ext['Hi Speed'] * MPH                   # máximo del periodo de archivo
ext['Rocio_D'] = rocio_magnus(ext.Temp_C_Wifi, ext['Out Hum'])
s = sdr.set_index('Fecha_Hora')
s['Rocio_S'] = s['Rocio_C'] if 'Rocio_C' in s else rocio_magnus(s.Temp_C, s['Humedad_%'])
agg = pd.DataFrame({'Viento_S': s.Viento_kmh.rolling(f'{VENTANA}min', min_periods=MINP).mean(),
                    'Rafaga_S': s.Rafaga_kmh.rolling(f'{VENTANA}min', min_periods=MINP).max(),
                    'Rocio_S': s.Rocio_S, 'Temp_S': s.Temp_C}).reset_index()
ex = pd.merge_asof(ext, agg.dropna(), left_on='Datetime', right_on='Fecha_Hora', direction='nearest',
                   tolerance=pd.Timedelta('5min')).dropna()
EXTRA = [('Dew Point (°C)', 'Rocio_D', 'Rocio_S', 'teal', 'instantaneous'),
         ('Wind Speed (km/h)', 'Viento_D', 'Viento_S', 'seagreen', f'{VENTANA}-min average'),
         ('Wind Gust (km/h)', 'Rafaga_D', 'Rafaga_S', 'saddlebrown', f'{VENTANA}-min maximum')]
filas2 = [{'Variable': n, 'Metodo': m, **metricas(ex[cw], ex[cs])} for n, cw, cs, _, m in EXTRA]
# cota de resolución: SDR redondeado a 1 °F como lo guarda la consola
t_f = np.round(ex.Temp_S * 9 / 5 + 32)
filas2.append({'Variable': 'Temperature (°C), SDR rounded to 1 °F', 'Metodo': 'instantaneous',
               **metricas(ex.Temp_C_Wifi, (t_f - 32) * 5 / 9)})
tabla2 = pd.DataFrame(filas2)
tabla2.to_csv(os.path.join(SALIDA, 'tabla_validacion_viento_rocio.csv'), index=False, float_format='%.5g')
print(tabla2[['Variable', 'Metodo', 'MAE', 'RMSE', 'Bias', 'r', 'R2', 'pendiente', 'N']].round(4).to_string(index=False))

estilo(label=16, ticks=13, legend=11)
fig, axs = plt.subplots(1, 3, figsize=(17, 5.8))
for ax, (n, cw, cs, col, m) in zip(axs, EXTRA):
    scatter_panel(ax, ex[cw], ex[cs], f'{n.split(" (")[0]} ({m})' if m != 'instantaneous' else n, col)
guardar(fig, 'Supplementary_S7_Scatter_Wind_DewPoint.pdf')

# Curva del desfase de reloj (MSE de temperatura vs desplazamiento aplicado al SDR)
estilo(label=16, ticks=13, legend=12)
fig, ax = plt.subplots(figsize=(9, 4.5))
ax.plot(CURVA.index, CURVA.values, color='darkred', lw=2)
ax.axvline(desfase, color='black', ls='--', lw=1.4, label=f'Minimum: {desfase:+d} min (MSE = {CURVA[desfase]:.4f} °C²)')
ax.set_xlabel(f'Time shift applied to {REC.lower()} series (min)'); ax.set_ylabel('Temperature MSE (°C²)')
ax.grid(True, linestyle=':', alpha=0.5); ax.legend(loc='upper center')
guardar(fig, 'Supplementary_S8_Clock_Offset_Curve.pdf')
print(f'\nListo: resultados en {SALIDA}')
