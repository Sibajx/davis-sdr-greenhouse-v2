"""
Estadística de confiabilidad del servicio SDR a partir de davis_monitor.log + CSV por minuto.
Adapta 'generar_figura_reliability_timeline_EN.py' (Figura 9) al log nuevo, que tiene:
  - watchdog multinivel:  Nivel 1   = subproceso rtldavis congelado -> reinicio
                          Nivel 1.5 = N s sin tramas válidas         -> re-sincronización
                          Nivel 2   = 3 cuelgues seguidos            -> libera el hardware USB
    (el log viejo solo tenía 'Watchdog SDR activado', equivalente a Nivel 1)
  - bloques '=== RESUMEN RF ===' acumulados por sesión (tramas, CRC OK, NON HEX, reinicios)
  - trazas 'non-hexadecimal number' (líneas basura de rtldavis)

Salidas (en <salida>, con prefijo <etiqueta>):
  Figure_9_Reliability_Timeline<suf>.pdf   (4 paneles)
  Figure_10_Data_Availability<suf>.pdf     (disponibilidad diaria de datos)
  tabla_log_resumen<suf>.csv / tabla_log_sesiones<suf>.csv / tabla_disponibilidad_diaria<suf>.csv
Uso: py -3.13 estadistica_log.py <log> <carpeta_csv> <salida> [sufijo]
"""
import os
import re
import sys

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from comun import cargar_sdr, estilo, sdr_limpio

estilo(label=20, ticks=16, legend=14)
sys.stdout.reconfigure(encoding="utf-8")
LOG = sys.argv[1] if len(sys.argv) > 1 else '../../nuevos/davis_monitor.log'
CSV_DIR = sys.argv[2] if len(sys.argv) > 2 else '../../nuevos'
SALIDA = sys.argv[3] if len(sys.argv) > 3 else '../figuras'
SUF = sys.argv[4] if len(sys.argv) > 4 else ''
os.makedirs(SALIDA, exist_ok=True)

# ============================================================================
# 1. PARSEO DEL LOG
# ============================================================================
RE_TS = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ \[(\w+)\] ([^:]+): (.*)$')
TIPOS = [
    ('Level 2 (USB hardware release)', re.compile(r'Watchdog Nivel 2')),
    ('Level 1.5 (receiver re-sync)', re.compile(r'Watchdog Nivel 1\.5')),
    ('Level 1 (frozen subprocess)', re.compile(r'Watchdog Nivel 1:|Watchdog SDR activado')),
]
eventos, sesiones, resumenes, otros = [], [], [], []
lineas = open(LOG, encoding='utf-8', errors='ignore').read().splitlines()
ultimo_ts, i = None, 0
while i < len(lineas):
    m = RE_TS.match(lineas[i])
    if m:
        ts, nivel, _, msg = pd.Timestamp(m.group(1)), m.group(2), m.group(3), m.group(4)
        ultimo_ts = ts
        es_inicio = 'INICIO DEL SISTEMA' in msg or 'Iniciando SDR rtldavis - Ganancia' in msg
        if sesiones and not es_inicio:
            if pd.notna(sesiones[-1]['fin']) and ts - sesiones[-1]['fin'] > pd.Timedelta('2min'):
                # actividad tras un APAGADO sin nueva línea de inicio (otro proceso seguía vivo)
                sesiones.append({'inicio': ts, 'fin': pd.NaT, 'ultima_linea': ts, 'version': 'unlabelled restart'})
            sesiones[-1]['ultima_linea'] = ts
        if 'INICIO DEL SISTEMA' in msg or 'Iniciando SDR rtldavis - Ganancia' in msg:
            version = 'v1.0 (multilevel watchdog)' if 'Ganancia' in msg else 'v1.0 (initial)'
            if sesiones and sesiones[-1]['inicio'] >= ts - pd.Timedelta('5s'):
                sesiones[-1]['version'] = version            # mismo arranque, dos líneas
            else:
                sesiones.append({'inicio': ts, 'fin': pd.NaT, 'ultima_linea': ts, 'version': version})
        elif 'APAGADO DEL SISTEMA' in msg and sesiones:
            sesiones[-1]['fin'] = ts
        for nombre, rx in TIPOS:
            if rx.search(msg):
                eventos.append((ts, nombre)); break
        else:
            if 'Proceso rtldavis iniciado' in msg: otros.append((ts, 'rtldavis_start'))
            elif 'terminó o cerró stdout' in msg: otros.append((ts, 'rtldavis_exit'))
            elif 'Sin actividad RF' in msg: otros.append((ts, 'no_rf'))
            elif 'Error validando CRC' in msg: otros.append((ts, 'nonhex_trace'))
            elif 'CRC inválidos acumulados' in msg: otros.append((ts, 'crc_acum'))
    elif lineas[i].startswith('=== RESUMEN RF'):
        bloque = {'ts': ultimo_ts}
        for j in range(i + 1, min(i + 9, len(lineas))):
            k = lineas[j].split(':')
            if len(k) == 2:
                bloque[k[0].strip()] = float(k[1].strip().rstrip('%'))
        resumenes.append(bloque)
    i += 1

ev = pd.DataFrame(eventos, columns=['ts', 'tipo']).sort_values('ts').reset_index(drop=True)
ot = pd.DataFrame(otros, columns=['ts', 'tipo'])
ses = pd.DataFrame(sesiones)
ses['apagado_limpio'] = ses['fin'].notna()          # False = corte de energía / caída sin registro
ses['fin'] = ses['fin'].fillna(ses['ultima_linea'])
ses = ses.drop(columns='ultima_linea')
ses['dur_h'] = (ses.fin - ses.inicio).dt.total_seconds() / 3600
rf = pd.DataFrame(resumenes)

print(f'Log: {len(lineas)} líneas, {ses.inicio.min()} -> {ultimo_ts}, {len(ses)} arranques del sistema')
print('Eventos watchdog por nivel:'); print(ev.tipo.value_counts().to_string())

# --- RESUMEN RF: incrementos por intervalo (los contadores son acumulados por sesión) ---
if len(rf):
    rf = rf.rename(columns={'Tramas Totales': 'tot', 'CRC OK': 'ok', 'CRC FAIL': 'fail',
                            'NON HEX (Basura)': 'nonhex', 'TXID FAIL': 'txid', 'Reinicios SDR': 'reinicios'})
    rf['sesion'] = (rf.tot.diff() < 0).cumsum()
    for c in ['tot', 'ok', 'nonhex', 'reinicios']:
        rf['d_' + c] = rf.groupby('sesion')[c].diff().fillna(rf[c])
    rf['exito_int'] = 100 * rf.d_ok / rf.d_tot.replace(0, np.nan)
    rf['basura_int'] = 100 * rf.d_nonhex / rf.d_tot.replace(0, np.nan)

# ============================================================================
# 2. CSV POR MINUTO: escrituras y disponibilidad
# ============================================================================
df, _ = cargar_sdr(CSV_DIR)
limpio, picos = sdr_limpio(df)
dt = df.Fecha_Hora.diff().dt.total_seconds()
continuos = dt[(dt > 0) & (dt <= 300)]            # intervalos dentro de tramos continuos
huecos = dt[dt > 300]

# ventana de análisis = días con registros
t0, t1 = df.Fecha_Hora.min().floor('D'), df.Fecha_Hora.max().ceil('D')
ev_v = ev[(ev.ts >= t0) & (ev.ts <= t1)]
tbf = ev_v.ts.diff().dt.total_seconds().dropna() / 60

# Weibull de 2 parámetros (MLE, localización fija en 0), como en el manuscrito
from scipy import stats as _st
_tbf_pos = tbf[tbf > 0]
WB = _st.weibull_min.fit(_tbf_pos, floc=0) if len(_tbf_pos) > 2 else (np.nan, 0, np.nan)

# MTTR: del evento watchdog al siguiente 'Proceso rtldavis iniciado' (resolución 1 s)
_arr = ot.loc[ot.tipo == 'rtldavis_start', 'ts'].sort_values()
_rec = pd.merge_asof(ev_v[['ts']].sort_values('ts'), _arr.rename('t_rec').to_frame(),
                     left_on='ts', right_on='t_rec', direction='forward', tolerance=pd.Timedelta('10min'))
MTTR = (_rec.t_rec - _rec.ts).dt.total_seconds().mean()

# disponibilidad diaria (minutos): válido / congelado-o-QC / sin registro
m = df.set_index('Fecha_Hora')
valido = (~limpio['Temp_C'].isna()).values
cnt = pd.DataFrame({'valid': valido, 'frozen': ~valido}, index=m.index).resample('1min').max()
cnt = cnt.fillna(False).astype(bool)
dia = pd.DataFrame({'Valid data': cnt.valid.resample('1D').sum(),
                    'Receiver without RF / QC-rejected': (cnt.frozen & ~cnt.valid).resample('1D').sum()})
dia = dia.reindex(pd.date_range(t0, t1 - pd.Timedelta('1D'), freq='1D'), fill_value=0)
dia['Service offline'] = 1440 - dia.sum(axis=1)
dia_pct = 100 * dia / 1440

# ============================================================================
# 3. TABLAS
# ============================================================================
resumen = {
    'Periodo CSV': f'{df.Fecha_Hora.min()} -> {df.Fecha_Hora.max()}',
    'Arranques del sistema (log)': len(ses),
    'Registros CSV': len(df),
    'Minutos posibles en el periodo': int((df.Fecha_Hora.max() - df.Fecha_Hora.min()).total_seconds() / 60),
    'Registros congelados (racha >=5 idénticos)': int(df.congelado.sum()),
    '% congelados': round(100 * df.congelado.mean(), 2),
    'Picos espurios Temp (QC)': int(picos['Temp_C'].sum()),
    'Picos espurios Hum (QC)': int(picos['Humedad_%'].sum()),
    'Registros válidos mientras el servicio registraba (%)': round(100 * valido.mean(), 2),
    'Disponibilidad válida (% de minutos del periodo)': round(100 * dia['Valid data'].sum() / (1440 * len(dia)), 2),
    'Intervalo medio de escritura (s, tramos continuos)': round(continuos.mean(), 3),
    'Jitter escritura σ (s)': round(continuos.std(), 4),
    'Huecos de escritura > 5 min': len(huecos),
    'Hueco máximo (h)': round(huecos.max() / 3600, 2) if len(huecos) else 0,
    'Eventos watchdog (ventana)': len(ev_v),
    'MTBF watchdog (min, media)': round(tbf.mean(), 2) if len(tbf) else np.nan,
    'TBF mediana (min)': round(tbf.median(), 2) if len(tbf) else np.nan,
    'Weibull forma beta (MLE, loc=0)': round(WB[0], 3),
    'Weibull escala eta (min)': round(WB[2], 2),
    'N intervalos TBF': len(tbf),
    'MTTR (s, watchdog -> rtldavis reiniciado)': round(MTTR, 2),
    'Cobertura temporal (registros / minutos del periodo, %)': round(
        100 * len(df) / ((df.Fecha_Hora.max() - df.Fecha_Hora.min()).total_seconds() / 60 + 1), 2),
    'Reinicios proceso rtldavis': int((ot.tipo == 'rtldavis_start').sum()),
    'Avisos "Sin actividad RF"': int((ot.tipo == 'no_rf').sum()),
    'Trazas non-hex (CRC sobre basura)': int((ot.tipo == 'nonhex_trace').sum()),
}
for nombre, _ in TIPOS:
    resumen[f'Watchdog {nombre}'] = int((ev_v.tipo == nombre).sum())
if len(rf):
    ult = rf.groupby('sesion').last()
    resumen['Tramas RF totales (RESUMEN RF)'] = int(ult.tot.sum())
    resumen['CRC OK'] = int(ult.ok.sum())
    resumen['NON HEX (basura)'] = int(ult.nonhex.sum())
    resumen['CRC FAIL'] = int(ult.fail.sum())
    resumen['Éxito CRC global (%)'] = round(100 * ult.ok.sum() / ult.tot.sum(), 2)
    resumen['Éxito CRC por intervalo 10 min: mediana (%)'] = round(rf.exito_int.median(), 2)
    resumen['Tramas CRC OK por minuto (mediana)'] = round((rf.d_ok / 10).median(), 2)

tabla = pd.Series(resumen, name='valor')
tabla.to_csv(os.path.join(SALIDA, f'tabla_log_resumen{SUF}.csv'), encoding='utf-8-sig')
print('\n' + tabla.to_string())

ses['eventos_watchdog'] = [((ev.ts >= a) & (ev.ts <= b)).sum() for a, b in zip(ses.inicio, ses.fin)]
ses.round(3).to_csv(os.path.join(SALIDA, f'tabla_log_sesiones{SUF}.csv'), index=False)
dia_out = dia.copy(); dia_out.index = dia_out.index.date
pd.concat([dia_out, dia_pct.round(1).add_suffix(' (%)').set_axis(dia_out.index)], axis=1) \
    .to_csv(os.path.join(SALIDA, f'tabla_disponibilidad_diaria{SUF}.csv'))
if len(rf):
    rf.round(3).to_csv(os.path.join(SALIDA, f'tabla_resumen_rf{SUF}.csv'), index=False)

# ============================================================================
# 4. FIGURA 9 (confiabilidad, 4 paneles)
# ============================================================================
COL = {TIPOS[0][0]: 'black', TIPOS[1][0]: 'darkorange', TIPOS[2][0]: 'firebrick'}
n_pan = 4 if len(rf) else 3
fig, axs = plt.subplots(n_pan, 1, figsize=(11, 4 * n_pan))
axa, axb, axc = axs[:3]

presentes = [n for n, _ in TIPOS if (ev_v.tipo == n).any()]
for k, nombre in enumerate(presentes):
    axa.eventplot(ev_v.ts[ev_v.tipo == nombre], lineoffsets=k, linelengths=0.8, colors=COL[nombre], linewidths=1.2)
activo = df.set_index('Fecha_Hora')['Temp_C'].resample('5min').count() > 0   # servicio escribiendo
bl = (activo != activo.shift()).cumsum()
for _, tr in activo[activo].groupby(bl[activo]):
    axa.axvspan(tr.index[0], tr.index[-1] + pd.Timedelta('5min'), color='0.90', zorder=0, lw=0)
axa.set_yticks(range(len(presentes)))
axa.set_yticklabels([p.split(' (')[0] for p in presentes], fontsize=13)
axa.set_xlim(t0, t1)
axa.xaxis.set_major_locator(mdates.DayLocator(interval=2 if (t1 - t0).days > 8 else 1))
axa.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
axa.set_title(f'(a) Watchdog events by escalation level (N = {len(ev_v)}; shaded = service recording)',
              fontsize=15, loc='left')
axa.grid(True, axis='x', linestyle=':', alpha=0.5)

if len(tbf):
    tipos_tbf = ev_v.tipo.iloc[1:].values
    for nombre in presentes:
        sel = tipos_tbf == nombre
        axb.scatter(np.arange(1, len(tbf) + 1)[sel], tbf.values[sel], color=COL[nombre], edgecolor='black',
                    linewidth=0.3, s=22, alpha=0.8, label=nombre)
    axb.axhline(tbf.mean(), color='darkblue', linestyle='--', lw=1.8, label=f'MTBF = {tbf.mean():.2f} min')
    axb.axhline(tbf.median(), color='darkblue', linestyle=':', lw=1.8, label=f'Median TBF = {tbf.median():.2f} min')
    axb.set_yscale('log')
axb.set_ylabel('TBF (min, log scale)'); axb.set_xlabel('Watchdog event number')
axb.set_title('(b) Time between consecutive watchdog events (TBF)', fontsize=15, loc='left')
axb.grid(True, which='both', linestyle=':', alpha=0.5); axb.legend(loc='upper right', fontsize=11, ncol=2)

idx = np.arange(1, len(continuos) + 1)
axc.scatter(idx, continuos.values, color='darkgreen', s=4, alpha=0.35, label='Observed intervals')
axc.axhline(60.0, color='black', lw=1.3, alpha=0.7, label='Nominal period (60 s)')
axc.axhline(continuos.mean(), color='darkred', linestyle='--', lw=1.8,
            label=fr'Mean = {continuos.mean():.2f} s, $\sigma$ (jitter) = {continuos.std():.3f} s')
axc.set_ylim(58.5, 62.5)
axc.set_ylabel('Write interval (s)'); axc.set_xlabel('Write number (per-minute record)')
axc.set_title(f'(c) Persistence layer stability ({len(huecos)} gaps > 5 min excluded)', fontsize=15, loc='left')
axc.grid(True, linestyle=':', alpha=0.5); axc.legend(loc='upper right')

if len(rf):
    axd = axs[3]
    for k, (_, r) in enumerate(rf.groupby('sesion')):   # una línea por sesión (no unir sesiones)
        axd.plot(r.ts, r.exito_int, color='darkblue', marker='o', ms=3, lw=1.2,
                 label='CRC success (per 10-min interval)' if k == 0 else None)
        axd.plot(r.ts, r.basura_int, color='firebrick', marker='s', ms=3, lw=1.0, alpha=0.7,
                 label='Non-hex garbage lines (per 10-min interval)' if k == 0 else None)
    axd.set_ylim(-3, 103); axd.set_ylabel('Share of received lines (%)')
    axd.xaxis.set_major_formatter(mdates.DateFormatter('%b %d\n%H:%M'))
    axd.set_title(f'(d) RF link quality from RESUMEN RF blocks (global CRC success = '
                  f'{resumen["Éxito CRC global (%)"]:.2f} %)', fontsize=15, loc='left')
    axd.grid(True, linestyle=':', alpha=0.5)
    axd.legend(loc='upper center', bbox_to_anchor=(0.5, -0.22), ncol=2, fontsize=12)

plt.tight_layout()
plt.savefig(os.path.join(SALIDA, f'Figure_9_Reliability_Timeline{SUF}.pdf'), bbox_inches='tight')
plt.close(fig)

# ============================================================================
# 5. FIGURA 10: disponibilidad diaria
# ============================================================================
fig, ax = plt.subplots(figsize=(12, 5.5))
x = np.arange(len(dia_pct)); base = np.zeros(len(dia_pct))
estilos = {'Valid data': dict(color='seagreen'),
           'Receiver without RF / QC-rejected': dict(color='0.7'),
           'Service offline': dict(facecolor='white', edgecolor='0.45', hatch='///')}
for c in dia_pct.columns:
    ax.bar(x, dia_pct[c], bottom=base, width=0.8, label=c, linewidth=0.6, **estilos[c])
    base += dia_pct[c].values
for xi, v in zip(x, dia_pct['Valid data']):
    if v > 8:
        ax.text(xi, v / 2, f'{v:.0f}%', ha='center', va='center', fontsize=11, color='white')
ax.set_xticks(x); ax.set_xticklabels([d.strftime('%b %d') for d in dia_pct.index], rotation=45, ha='right')
ax.set_ylabel('Share of day (%)'); ax.set_ylim(0, 100)
ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.25), ncol=3, fontsize=13)
ax.grid(True, axis='y', linestyle=':', alpha=0.5)
plt.tight_layout()
plt.savefig(os.path.join(SALIDA, f'Figure_10_Data_Availability{SUF}.pdf'), bbox_inches='tight')
plt.close(fig)
print(f'\nFiguras y tablas guardadas en {SALIDA}')
