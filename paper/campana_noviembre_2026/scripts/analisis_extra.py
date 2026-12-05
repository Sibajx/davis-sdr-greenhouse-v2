"""
Análisis adicionales con los datos que no se habían usado (carpeta datos/ del servicio).

  E1  Corrección de protocolo: decodificación original v1.0 vs re-decodificada (trama por trama)
  E2  Deriva de frecuencia del receptor vs temperatura exterior y temperatura interior de la consola
  E3  Calidad del enlace por día y hora, y su relación con el clima
  E4  Tiempos de llegada de las tramas: periodo de transmisión del ISS y actualización por sensor
  E5  Extremos y VPD: máximos/mínimos del SDR vs Hi/Low de la consola; VPD SDR vs VPD de la oficial
  E6  Dirección del viento dominante: SDR vs consola (v1.0 original, v1.0 corregida, v2.2)

Las bases SQLite se copian a una carpeta temporal (no se modifican los originales).
Uso: py -3.13 analisis_extra.py <carpeta datos/datos> <datos buenos> <estudio_v2> <salida>
"""
import glob
import os
import shutil
import sqlite3
import sys
import tempfile

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from comun import cargar_weatherlink, encontrar_desfase_minutos, estilo, metricas

sys.stdout.reconfigure(encoding='utf-8')
DATOS = sys.argv[1] if len(sys.argv) > 1 else '../../datos/datos'
BUENOS = sys.argv[2] if len(sys.argv) > 2 else '../../datos buenos'
V2 = sys.argv[3] if len(sys.argv) > 3 else '../../estudio_v2'
SALIDA = sys.argv[4] if len(sys.argv) > 4 else '../figuras_nov_7a16/analisis_extra'
os.makedirs(SALIDA, exist_ok=True)
NOV = (pd.Timestamp('2026-11-07'), pd.Timestamp('2026-11-17'))
AGO = (pd.Timestamp('2026-08-29'), pd.Timestamp('2026-09-04'))
F_C = lambda f: (f - 32) * 5 / 9
RES = {}                                   # resultados numéricos para el resumen final
pd.set_option('display.width', 220)

# ------------------------------------------------------------------ utilidades
tmp = tempfile.mkdtemp(prefix='davis_extra_')
_con = {}


def db(rel):
    if rel not in _con:
        base = os.path.join(DATOS, rel)
        for suf in ['', '-wal', '-shm']:
            if os.path.exists(base + suf):
                shutil.copy2(base + suf, os.path.join(tmp, rel.replace('/', '_') + suf))
        _con[rel] = sqlite3.connect(os.path.join(tmp, rel.replace('/', '_')))
    return _con[rel]


def guardar(fig, nombre):
    fig.tight_layout()
    fig.savefig(os.path.join(SALIDA, nombre), bbox_inches='tight')
    plt.close(fig)
    print('  ->', nombre)


def panel_disp(ax, x, y, titulo, color, xl, yl):
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = metricas(x, y)
    ax.scatter(x, y, s=9, alpha=0.4, color=color, edgecolor='none')
    lo, hi = np.nanmin([x.min(), y.min()]), np.nanmax([x.max(), y.max()])
    mg = (hi - lo) * 0.05
    r = [lo - mg, hi + mg]
    ax.plot(r, r, 'k--', lw=1.3, label='1:1 Line')
    ax.plot(r, m['pendiente'] * np.array(r) + m['intercepto'], color='black', lw=1.6, alpha=0.8,
            label='Regression')
    ax.set_xlim(r); ax.set_ylim(r)
    ax.set_xlabel(xl); ax.set_ylabel(yl); ax.set_title(titulo, fontsize=12)
    ax.grid(True, linestyle=':', alpha=0.5)
    ax.text(0.04, 0.96, f"$r$ = {m['r']:.3f}\nMAE = {m['MAE']:.3g}\nBias = {m['Bias']:+.3g}\nslope = {m['pendiente']:.3f}",
            transform=ax.transAxes, va='top', fontsize=9.5, bbox=dict(boxstyle='round', fc='white', alpha=0.85))
    ax.legend(loc='lower right', fontsize=8)
    return m


def utc_a_local():
    """Desfase local-UTC a partir de la tabla resumen (tiene timestamp local y ts_unix)."""
    r = pd.read_sql('select timestamp, ts_unix from resumen limit 1', db('db/eventos_davis.db'))
    return pd.Timestamp(r.timestamp[0]).round('min') - pd.to_datetime(r.ts_unix[0], unit='s').round('min')


OFF_LOC = utc_a_local()

# ------------------------------------------------------------------ cargas comunes
oficial_nov = cargar_weatherlink(os.path.join(V2, 'download.csv'))
oficial_nov = oficial_nov[(oficial_nov.Datetime > NOV[0]) & (oficial_nov.Datetime <= NOV[1])].copy()
oficial_ago = cargar_weatherlink(os.path.join(BUENOS, 'davis_wifi_logger.csv'))
oficial_ago = oficial_ago[(oficial_ago.Datetime > AGO[0]) & (oficial_ago.Datetime <= AGO[1])].copy()
for o in (oficial_nov, oficial_ago):
    for c in ['Hi Temp', 'Low Temp', 'Hi Solar Rad.', 'Hi UV', 'In Temp', 'In Hum']:
        o[c] = pd.to_numeric(o[c], errors='coerce')

arch = sorted(glob.glob(os.path.join(DATOS, 'csv', '2026', '11', 'historial_davis_2026-11-*.csv*')))
hist = pd.concat([pd.read_csv(a) for a in arch], ignore_index=True)
hist['t'] = pd.to_datetime(hist.Fecha_Hora)
hist = hist[(hist.t >= NOV[0]) & (hist.t < NOV[1])].sort_values('t').set_index('t')
print(f'Historial por minuto nov: {len(hist)} filas ({len(arch)} archivos)')

# control de calidad del viento por minuto: picos de tramas corruptas (p. ej. 9-nov 22:31, 135 km/h)
for c in ['Viento_Max_kmh', 'Rafaga_Max_kmh', 'Viento_Prom_kmh']:
    med = hist[c].rolling(61, center=True, min_periods=10).median()
    pico = (hist[c] > 150) | (hist[c] > np.maximum(40, 4 * med))
    if pico.any():
        print(f'QC {c}: {int(pico.sum())} pico(s) eliminados ->', list(hist.index[pico].astype(str)))
    hist.loc[pico, c] = np.nan
RES['QC_viento'] = int(pico.sum())

# desfase del reloj del CSV por minuto respecto a la oficial (misma técnica del estudio)
DES_NOV = encontrar_desfase_minutos(oficial_nov.Datetime, oficial_nov.Temp_C_Wifi, hist.index, hist.Temp_C)
print(f'Desfase reloj historial-nov vs oficial: {DES_NOV} min')
hist.index = hist.index + pd.Timedelta(minutes=DES_NOV)

# ====================================================================================
# E1  Corrección de protocolo (v1.0 original vs re-decodificada)
# ====================================================================================
print('\n=== E1 Corrección de protocolo ===')
L = pd.read_sql('select timestamp, tipo_paquete tL, temp_c, humedad_pct, indice_uv, radiacion_w_m2, '
                'viento_kmh, viento_dir_grados, rafaga_kmh, trama_hex from eventos', db('legado_v23/eventos_davis.db'))
M = pd.read_sql('select timestamp, tipo_paquete tM, temp_c, humedad_pct, indice_uv, radiacion_w_m2, '
                'viento_kmh, viento_dir_grados, rafaga_kmh, trama_hex from eventos', db('db/historico_v23_migrado.db'))
J = L.merge(M, on=['timestamp', 'trama_hex'], suffixes=('_L', '_M'))
filas = []
for tipo, var, nom in [('TEMPERATURE', 'temp_c', 'Temperature (°C)'), ('HUMIDITY', 'humedad_pct', 'Humidity (%)'),
                       ('SOLAR_RAD', 'radiacion_w_m2', 'Solar (W/m²)'), ('UV_INDEX', 'indice_uv', 'UV index'),
                       (None, 'viento_kmh', 'Wind speed (km/h)'), (None, 'viento_dir_grados', 'Wind direction (°)'),
                       ('VIENTO_RAFAGA', 'rafaga_kmh', 'Wind gust (km/h)')]:
    s = J if tipo is None else J[J.tM == tipo]
    d = s[var + '_M'] - s[var + '_L']
    if var == 'viento_dir_grados':
        d = (d + 180) % 360 - 180
    filas.append({'Variable': nom, 'Tramas': len(s), 'Tramas con cambio (%)': 100 * (d.abs() > 1e-6).mean(),
                  'Cambio medio': d.mean(), 'Cambio máx. abs.': d.abs().max()})
t1 = pd.DataFrame(filas)
tipos = pd.crosstab(J.tL, J.tM)
t1.round(4).to_csv(os.path.join(SALIDA, 'E1_tabla_correccion_protocolo.csv'), index=False, encoding='utf-8-sig')
tipos.to_csv(os.path.join(SALIDA, 'E1_tabla_tipos_trama.csv'), encoding='utf-8-sig')
print(f'Tramas emparejadas: {len(J)} de {len(L)} (original) / {len(M)} (corregida)')
print(t1.round(3).to_string(index=False))
reclas = tipos.where(~np.eye(*tipos.shape, dtype=bool) if tipos.shape[0] == tipos.shape[1] else tipos.notna())
cambios_tipo = [(a, b, int(tipos.loc[a, b])) for a in tipos.index for b in tipos.columns if a != b and tipos.loc[a, b] > 0]
print('Reclasificaciones de tipo:', cambios_tipo)
RES['E1'] = dict(tabla=t1, reclasif=cambios_tipo, n=len(J))

estilo(label=13, ticks=11, legend=10)
fig, axs = plt.subplots(1, 3, figsize=(15, 4.2))
for ax, (tipo, var, nom, col, ancho) in zip(axs, [('TEMPERATURE', 'temp_c', 'Temperature (°C)', 'darkred', 0.01),
                                                ('UV_INDEX', 'indice_uv', 'UV index (UVI)', 'indigo', 0.01),
                                                (None, 'viento_dir_grados', 'Wind direction (°)', 'seagreen', 1)]):
    s = J if tipo is None else J[J.tM == tipo]
    d = s[var + '_M'] - s[var + '_L']
    if var == 'viento_dir_grados':
        d = (d + 180) % 360 - 180
    lim = max(d.abs().max(), ancho * 3)
    ax.hist(d, bins=np.arange(-lim - ancho / 2, lim + ancho, ancho), color=col, alpha=0.85)
    ax.set_yscale('log'); ax.set_xlabel(f'Corrected − original, {nom}'); ax.set_ylabel('Frames')
    ax.set_title(f'{nom}: {100 * (d.abs() > 1e-6).mean():.1f}% of frames changed', fontsize=11)
    ax.grid(True, linestyle=':', alpha=0.5)
guardar(fig, 'Figure_E1_Protocol_Correction.pdf')

# ====================================================================================
# E2  Deriva de frecuencia vs temperatura
# ====================================================================================
print('\n=== E2 Deriva de frecuencia ===')
EN = pd.read_sql('select * from enlace', db('db/eventos_davis.db'))
EN['t'] = pd.to_datetime(EN.ts_unix, unit='s') + OFF_LOC
EN = EN[(EN.t >= NOV[0]) & (EN.t < NOV[1]) & (EN.esperadas > 0)].set_index('t').sort_index()
FREQ_MHZ = 915.0                                    # centro de la banda 902-928 MHz
EN['ppm'] = EN.error_freq_hz / FREQ_MHZ
f30 = EN.error_freq_hz.resample('30min', closed='right', label='right').mean()
o = oficial_nov.set_index('Datetime')
d2 = pd.DataFrame({'freq_hz': f30, 'T_ext': o.Temp_C_Wifi, 'T_int': F_C(o['In Temp'])}).dropna()
r_ext = stats.pearsonr(d2.freq_hz, d2.T_ext)
r_int = stats.pearsonr(d2.freq_hz, d2.T_int)
reg_ext = stats.linregress(d2.T_ext, d2.freq_hz)
reg_int = stats.linregress(d2.T_int, d2.freq_hz)
RES['E2'] = dict(media_hz=EN.error_freq_hz.mean(), sd_hz=EN.error_freq_hz.std(),
                 media_ppm=EN.ppm.mean(), sd_ppm=EN.ppm.std(),
                 p01=EN.error_freq_hz.quantile(0.01), p99=EN.error_freq_hz.quantile(0.99),
                 r_ext=r_ext.statistic, p_ext=r_ext.pvalue, pend_ext=reg_ext.slope,
                 r_int=r_int.statistic, p_int=r_int.pvalue, pend_int=reg_int.slope, n=len(d2))
print({k: round(v, 4) if isinstance(v, float) else v for k, v in RES['E2'].items()})
pd.Series(RES['E2']).to_csv(os.path.join(SALIDA, 'E2_tabla_deriva_frecuencia.csv'), encoding='utf-8-sig')

estilo(label=13, ticks=11, legend=10)
fig = plt.figure(figsize=(15, 7.5))
gs = fig.add_gridspec(2, 3)
a1 = fig.add_subplot(gs[0, :2]); a2 = fig.add_subplot(gs[1, :2], sharex=a1)
a3 = fig.add_subplot(gs[0, 2]); a4 = fig.add_subplot(gs[1, 2])
a1.plot(f30.index, f30 / 1000, color='darkslategray', lw=1.2)
a1.set_ylabel('Frequency error (kHz)'); a1.grid(True, linestyle=':', alpha=0.5)
a1.set_title(f'(a) Mean receiver frequency error: {RES["E2"]["media_hz"]:.0f} Hz '
             f'({RES["E2"]["media_ppm"]:.2f} ppm), σ = {RES["E2"]["sd_hz"]:.0f} Hz', fontsize=12, loc='left')
a2.plot(o.index, o.Temp_C_Wifi, color='darkred', lw=1.4, label='Outdoor (ISS)')
a2.plot(o.index, F_C(o['In Temp']), color='darkorange', lw=1.4, label='Indoor (console)')
a2.set_ylabel('Temperature (°C)'); a2.legend(loc='upper right'); a2.grid(True, linestyle=':', alpha=0.5)
a2.set_title('(b) Official station temperatures', fontsize=12, loc='left')
a2.xaxis.set_major_locator(mdates.DayLocator()); a2.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
plt.setp(a1.get_xticklabels(), visible=False)
for ax, col, reg, rr, nom, c, let in [(a3, 'T_ext', reg_ext, r_ext, 'Outdoor temperature (°C)', 'darkred', 'c'),
                                      (a4, 'T_int', reg_int, r_int, 'Indoor temperature (°C)', 'darkorange', 'd')]:
    ax.scatter(d2[col], d2.freq_hz / 1000, s=10, alpha=0.5, color=c, edgecolor='none')
    xx = np.linspace(d2[col].min(), d2[col].max(), 10)
    ax.plot(xx, (reg.intercept + reg.slope * xx) / 1000, color='black', lw=1.5)
    ax.set_xlabel(nom); ax.set_ylabel('Frequency error (kHz)'); ax.grid(True, linestyle=':', alpha=0.5)
    ax.set_title(f'({let}) $r$ = {rr.statistic:.2f}, slope = {reg.slope:.0f} Hz/°C', fontsize=11, loc='left')
guardar(fig, 'Figure_E2_Frequency_Drift.pdf')

# ====================================================================================
# E3  Calidad del enlace por día/hora y clima
# ====================================================================================
print('\n=== E3 Calidad del enlace ===')
h = EN[['validas', 'esperadas', 'danadas', 'sin_rastro', 'crc_ruido']].resample('1h').sum()
h['pdr'] = 100 * h.validas / h.esperadas
h['ruido_min'] = h.crc_ruido / 60
clima = hist[['Temp_C', 'Humedad_%', 'Radiacion_Prom_W_m2', 'Viento_Prom_kmh']].resample('1h').mean()
hc = h.join(clima, how='inner').dropna()
corr = []
for c, nom in [('Temp_C', 'Temperatura'), ('Humedad_%', 'Humedad'), ('Radiacion_Prom_W_m2', 'Radiación'),
               ('Viento_Prom_kmh', 'Viento')]:
    for y, ny in [('pdr', 'PDR horaria'), ('ruido_min', 'Detecciones falsas/min')]:
        rho = stats.spearmanr(hc[c], hc[y])
        corr.append({'Variable climática': nom, 'Indicador': ny, 'rho Spearman': rho.statistic, 'p': rho.pvalue})
t3 = pd.DataFrame(corr)
t3.round(4).to_csv(os.path.join(SALIDA, 'E3_tabla_enlace_vs_clima.csv'), index=False, encoding='utf-8-sig')
por_hora = h.groupby(h.index.hour)[['pdr', 'ruido_min']].mean()
RES['E3'] = dict(tabla=t3, pdr_min_hora=por_hora.pdr.idxmin(), pdr_min=por_hora.pdr.min(),
                 pdr_max=por_hora.pdr.max(), ruido_max_hora=por_hora.ruido_min.idxmax(),
                 ruido_min_hora=por_hora.ruido_min.idxmin(), ruido_rango=(por_hora.ruido_min.min(), por_hora.ruido_min.max()),
                 horas_pdr_bajo=int((h.pdr < 95).sum()), horas=len(h))
print(t3.round(3).to_string(index=False))
print(por_hora.round(2).T.to_string())

estilo(label=13, ticks=11, legend=10)
fig, (b1, b2) = plt.subplots(1, 2, figsize=(15, 4.8), gridspec_kw={'width_ratios': [1.6, 1]})
mat = h.pdr.to_frame().assign(d=h.index.normalize(), hr=h.index.hour).pivot(index='d', columns='hr', values='pdr')
im = b1.imshow(mat.values, aspect='auto', cmap='Blues', vmin=90, vmax=100, interpolation='nearest')
b1.set_yticks(range(len(mat))); b1.set_yticklabels([d.strftime('%b %d') for d in mat.index])
b1.set_xticks(range(0, 24, 2)); b1.set_xlabel('Hour of day'); b1.set_title('(a) Hourly packet delivery ratio (%)', loc='left', fontsize=12)
cb = fig.colorbar(im, ax=b1, pad=0.01); cb.set_label('PDR (%)')
b2.plot(por_hora.index, por_hora.ruido_min, color='firebrick', marker='o', ms=4, lw=1.6)
b2.set_ylim(0, por_hora.ruido_min.max() * 1.15)     # escala desde cero: la variación real es de ±1 %
b2.set_xlabel('Hour of day'); b2.set_ylabel('False detections per minute')
b2.set_title('(b) Demodulator false detections (CRC noise)', loc='left', fontsize=12)
b2.set_xticks(range(0, 24, 3)); b2.grid(True, linestyle=':', alpha=0.5)
guardar(fig, 'Figure_E3_Link_Quality_Daily.pdf')

# ====================================================================================
# E4  Tiempos de llegada de las tramas
# ====================================================================================
print('\n=== E4 Tiempos de llegada ===')
ev = pd.read_sql(f"select ts_unix, tipo_paquete from eventos where timestamp >= '{NOV[0]}' and timestamp < '{NOV[1]}' "
                 'order by ts_unix', db('db/eventos_davis.db'))
dt = ev.ts_unix.diff().dropna()
base = dt[(dt > 2.3) & (dt < 2.8)]
PERIODO_TEO = (41 + 0) / 16                                  # TX id 0 -> 2.5625 s
k = np.round(dt / base.median())
perdidas = (k - 1).clip(lower=0)
upd = {}
for tipo, g in ev.groupby('tipo_paquete'):
    d = g.ts_unix.diff().dropna()
    upd[tipo] = d.median()
t4 = pd.Series(upd, name='intervalo mediano (s)').sort_values()
RES['E4'] = dict(periodo=base.median(), periodo_media=base.mean(), jitter_ms=1000 * base.std(), teo=PERIODO_TEO,
                 n=len(dt), pct_consecutivas=100 * (k == 1).mean(), perdidas=int(perdidas.sum()),
                 hueco_max_s=dt.max(), upd=t4)
pd.concat([t4, pd.Series({'periodo_medido_s': base.median(), 'periodo_teorico_s': PERIODO_TEO,
                          'jitter_ms': 1000 * base.std(), 'tramas_consecutivas_%': 100 * (k == 1).mean()})]) \
    .to_csv(os.path.join(SALIDA, 'E4_tabla_tiempos_llegada.csv'), encoding='utf-8-sig')
print({k_: (round(v, 4) if isinstance(v, float) else v) for k_, v in RES['E4'].items() if k_ != 'upd'})
print(t4.round(2).to_string())

estilo(label=13, ticks=11, legend=10)
fig, (c1, c2) = plt.subplots(1, 2, figsize=(15, 4.6))
c1.hist(dt[dt < 13], bins=np.arange(0, 13, 0.05), color='steelblue')
for m_ in range(1, 6):
    c1.axvline(m_ * PERIODO_TEO, color='black', ls=':', lw=1)
c1.set_yscale('log'); c1.set_xlabel('Time between consecutive valid frames (s)'); c1.set_ylabel('Count')
c1.set_title(f'(a) Arrival intervals: period = {base.median():.4f} s (theory {PERIODO_TEO:.4f} s), '
             f'jitter σ = {1000 * base.std():.1f} ms', loc='left', fontsize=11)
c1.grid(True, linestyle=':', alpha=0.5)
nombres = {'TEMPERATURE': 'Temperature', 'RAIN_RATE': 'Rain rate', 'RAIN_COUNTER': 'Rain counter',
           'HUMIDITY': 'Humidity', 'VIENTO_RAFAGA': 'Wind gust', 'SOLAR_RAD': 'Solar radiation',
           'UV_INDEX': 'UV index'}
c2.barh([nombres.get(i, i) for i in t4.index], t4.values, color='slategray')
for y_, v_ in enumerate(t4.values):
    c2.text(v_ + 0.5, y_, f'{v_:.1f} s', va='center', fontsize=10)
c2.set_xlabel('Median update interval (s)'); c2.set_xlim(0, t4.max() * 1.18)
c2.set_title('(b) Update interval per sensor message', loc='left', fontsize=11)
c2.grid(True, axis='x', linestyle=':', alpha=0.5)
guardar(fig, 'Figure_E4_Frame_Timing.pdf')

# ====================================================================================
# E5  Extremos (Hi/Low) y VPD
# ====================================================================================
print('\n=== E5 Extremos y VPD ===')
roll = pd.DataFrame({
    'Tmax': hist.Temp_Max_C.rolling('30min').max(), 'Tmin': hist.Temp_Min_C.rolling('30min').min(),
    'Smax': hist.Radiacion_Max_W_m2.rolling('30min').max(), 'Umax': hist.UV_Max.rolling('30min').max(),
    'Vmax': hist.Viento_Max_kmh.rolling('30min').max(), 'VPD': hist.VPD_kPa})
e5 = pd.merge_asof(oficial_nov.sort_values('Datetime'), roll.reset_index(), left_on='Datetime', right_on='t',
                   direction='nearest', tolerance=pd.Timedelta('2min'))
es = lambda T: 0.6108 * np.exp(17.27 * T / (T + 237.3))
e5['VPD_D'] = es(e5.Temp_C_Wifi) * (1 - e5['Out Hum'] / 100)
e5['HiT'], e5['LoT'] = F_C(e5['Hi Temp']), F_C(e5['Low Temp'])
e5['HiV'] = e5['Hi Speed'] * 1.609344
PAN = [('HiT', 'Tmax', 'Max temperature (°C)', 'darkred'), ('LoT', 'Tmin', 'Min temperature (°C)', 'royalblue'),
       ('Hi Solar Rad.', 'Smax', 'Max solar radiation (W/m²)', 'darkorange'), ('Hi UV', 'Umax', 'Max UV index', 'indigo'),
       ('HiV', 'Vmax', 'Max wind speed (km/h)', 'seagreen'), ('VPD_D', 'VPD', 'Vapour pressure deficit (kPa)', 'teal')]
filas = []
estilo(label=12, ticks=10, legend=9)
fig, axs = plt.subplots(2, 3, figsize=(15, 9.5))
for ax, (cd, cs, nom, col) in zip(axs.flat, PAN):
    s = e5[[cd, cs]].dropna()
    m = panel_disp(ax, s[cd], s[cs], nom, col, 'Davis console', 'SDR')
    filas.append({'Variable': nom, **{k_: m[k_] for k_ in ['MAE', 'RMSE', 'Bias', 'r', 'R2', 'pendiente', 'N']}})
t5 = pd.DataFrame(filas)
t5.round(4).to_csv(os.path.join(SALIDA, 'E5_tabla_extremos_vpd.csv'), index=False, encoding='utf-8-sig')
RES['E5'] = t5
print(t5.round(3).to_string(index=False))
guardar(fig, 'Figure_E5_Extremes_VPD.pdf')

# ====================================================================================
# E6  Dirección del viento dominante
# ====================================================================================
print('\n=== E6 Dirección del viento ===')
CARD = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
sector = lambda g: (np.round(np.asarray(g, float) / 22.5) % 16)


def dominante(dir_min, ref_times):
    """Sector de 16 puntos más frecuente en los 30 min que terminan en cada hora de la oficial."""
    sec = pd.Series(sector(dir_min.values), index=dir_min.index).dropna()
    out = []
    for t in ref_times:
        w = sec[(sec.index > t - pd.Timedelta('30min')) & (sec.index <= t)]
        out.append(w.mode().iloc[0] if len(w) else np.nan)
    return np.array(out, float)


def comparar(ofi, dir_min, nombre):
    o = ofi[ofi['Wind Dir'].isin(CARD)].copy()
    o['sec_D'] = o['Wind Dir'].map({c: i for i, c in enumerate(CARD)}).astype(float)
    o['sec_S'] = dominante(dir_min, o.Datetime)
    o = o.dropna(subset=['sec_S'])
    diff = ((o.sec_S - o.sec_D + 8) % 16) - 8
    print(f'{nombre}: N={len(o)} exacto={100 * (diff == 0).mean():.1f}% ±1={100 * (diff.abs() <= 1).mean():.1f}% '
          f'sesgo medio={diff.mean() * 22.5:+.1f}°')
    return {'Conjunto': nombre, 'N': len(o), 'Mismo sector (%)': 100 * (diff == 0).mean(),
            '±1 sector (%)': 100 * (diff.abs() <= 1).mean(), 'Sesgo medio (°)': diff.mean() * 22.5}, diff


def a_local_ofs(serie, ofi):
    """Aplica al SDR el desfase de reloj detectado con la temperatura (mismo método del estudio)."""
    return serie


# v2.2 (noviembre): dirección promedio por minuto, solo con viento
dn = hist.loc[hist.Viento_Prom_kmh > 0, 'Direccion_Prom_Grados'].dropna()
# v1.0 original (agosto): historial por minuto del estudio publicado
ha = pd.concat([pd.read_csv(a) for a in sorted(glob.glob(os.path.join(BUENOS, 'historial_davis_2026-0*.csv')))])
ha['t'] = pd.to_datetime(ha.Fecha_Hora, format='mixed')
ha = ha[(ha.t >= AGO[0]) & (ha.t < AGO[1])].set_index('t').sort_index()
DES_AGO = encontrar_desfase_minutos(oficial_ago.Datetime, oficial_ago.Temp_C_Wifi, ha.index, ha.Temp_C)
ha.index = ha.index + pd.Timedelta(minutes=DES_AGO)
da_orig = ha.loc[ha.Viento_kmh > 0, 'Direccion_Grados'].dropna()
# v1.0 corregida (re-decodificada): resumen por minuto del histórico migrado
rm = pd.read_sql(f"select timestamp, temp_c, viento_prom_kmh, viento_dir_prom from resumen "
                 f"where timestamp >= '{AGO[0]}' and timestamp < '{AGO[1]}'", db('db/historico_v23_migrado.db'))
rm['t'] = pd.to_datetime(rm.timestamp); rm = rm.set_index('t').sort_index()
DES_MIG = encontrar_desfase_minutos(oficial_ago.Datetime, oficial_ago.Temp_C_Wifi, rm.index, rm.temp_c)
rm.index = rm.index + pd.Timedelta(minutes=DES_MIG)
da_corr = rm.loc[rm.viento_prom_kmh > 0, 'viento_dir_prom'].dropna()
print(f'Desfases: ago original {DES_AGO} min, ago corregida {DES_MIG} min, nov {DES_NOV} min')

res6, difs = [], {}
for ofi, serie, nom in [(oficial_ago, da_orig, 'Version 1 original (Aug-Sep)'),
                        (oficial_ago, da_corr, 'Version 1 corrected (Aug-Sep)'),
                        (oficial_nov, dn, 'Version 2 (Nov 7-16)')]:
    r_, d_ = comparar(ofi, serie, nom)
    res6.append(r_); difs[nom] = d_
t6 = pd.DataFrame(res6)
t6.round(2).to_csv(os.path.join(SALIDA, 'E6_tabla_direccion_viento.csv'), index=False, encoding='utf-8-sig')
RES['E6'] = t6

estilo(label=13, ticks=11, legend=10)
fig, ax = plt.subplots(figsize=(11, 4.8))
ancho = 0.27
for i, (nom, d_) in enumerate(difs.items()):
    pct = (d_.value_counts(normalize=True) * 100).reindex(range(-8, 8), fill_value=0)
    ax.bar(np.arange(-8, 8) + (i - 1) * ancho, pct.values, width=ancho, label=nom,
           color=['lightcoral', 'firebrick', 'darkblue'][i])
ax.set_xticks(range(-8, 8)); ax.set_xlim(-4.6, 4.6)
ax.set_xlabel('Dominant direction difference, SDR − console (16-point sectors of 22.5°)')
ax.set_ylabel('Share of 30-min records (%)'); ax.legend(); ax.grid(True, axis='y', linestyle=':', alpha=0.5)
guardar(fig, 'Figure_E6_Wind_Direction.pdf')

for c in _con.values():
    c.close()
shutil.rmtree(tmp, ignore_errors=True)
print(f'\nListo: {SALIDA}')
