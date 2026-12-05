"""
Confiabilidad de recepción: v2.3 (campaña ago-sep) vs v3.2 + rtldavis-crc (noviembre).

Fuentes (carpeta datos/ del servicio):
  db/historico_v23_migrado.db   tabla resumen (paquetes / esperados por minuto) de la v2.3
  db/eventos_davis.db           tabla resumen y tabla enlace de la v3.2
  legado_v23/davis_monitor.log  reinicios del watchdog de la v2.3
  logs/davis_monitor.log        reinicios del watchdog y errores USB de la v3.2
Las bases se copian a una carpeta temporal antes de abrirlas (la activa está en modo WAL),
así nunca se modifican los originales.

Salidas: tabla_confiabilidad_versiones.csv, Figure_11_Reliability_Versions.pdf
Uso: py -3.13 confiabilidad_versiones.py <carpeta datos/datos> <salida>
"""
import os
import re
import shutil
import sqlite3
import sys
import tempfile

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from comun import estilo

sys.stdout.reconfigure(encoding='utf-8')
DATOS = sys.argv[1] if len(sys.argv) > 1 else '../../datos/datos'
SALIDA = sys.argv[2] if len(sys.argv) > 2 else '../figuras_nov_7a16/confiabilidad'
os.makedirs(SALIDA, exist_ok=True)

VERSIONES = {
    'Version 1 (v2.3, Aug 29 - Sep 3)': dict(db='db/historico_v23_migrado.db', log='legado_v23/davis_monitor.log',
                                  ini='2026-08-29', fin='2026-09-04', patron=r'Watchdog SDR activado',
                                  color='firebrick'),
    'Version 2 (v3.2 + crc, Nov 7-16)': dict(db='db/eventos_davis.db', log='logs/davis_monitor.log',
                                           ini='2026-11-07', fin='2026-11-17', patron=r'Watchdog: reiniciando',
                                           color='darkblue'),
}
tmp = tempfile.mkdtemp(prefix='davis_db_')
_conexiones = {}


def abrir(rel):
    """Copia la base (con su -wal/-shm) a una carpeta temporal una sola vez y la abre."""
    if rel not in _conexiones:
        base = os.path.join(DATOS, rel)
        for suf in ['', '-wal', '-shm']:
            if os.path.exists(base + suf):
                shutil.copy2(base + suf, os.path.join(tmp, os.path.basename(base) + suf))
        _conexiones[rel] = sqlite3.connect(os.path.join(tmp, os.path.basename(base)))
    return _conexiones[rel]


def eventos_log(rel, patron, ini, fin):
    rx = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ .*' + patron)
    ts = [pd.Timestamp(m.group(1)) for l in open(os.path.join(DATOS, rel), encoding='utf-8', errors='ignore')
          if (m := rx.match(l))]
    s = pd.Series(ts, dtype='datetime64[ns]')
    return s[(s >= ini) & (s < fin)].reset_index(drop=True)


filas, series = {}, {}
for nombre, v in VERSIONES.items():
    ini, fin = pd.Timestamp(v['ini']), pd.Timestamp(v['fin'])
    c = abrir(v['db'])
    r = pd.read_sql(f"select timestamp, paquetes, paquetes_esperados, calidad_pct from resumen "
                    f"where timestamp >= '{v['ini']}' and timestamp < '{v['fin']}'", c)
    r['t'] = pd.to_datetime(r.timestamp)
    rej = pd.date_range(ini, fin - pd.Timedelta('1min'), freq='1min')
    full = r.set_index('t').reindex(rej)
    sin = full.paquetes.fillna(0) == 0
    bl = (sin != sin.shift()).cumsum()
    cap = np.minimum(r.paquetes, r.paquetes_esperados)
    wd = eventos_log(v['log'], v['patron'], ini, fin)
    tbf = wd.diff().dropna().dt.total_seconds() / 60
    minutos = len(rej)
    filas[nombre] = {
        'Días analizados': minutos / 1440,
        'Paquetes recibidos': int(r.paquetes.sum()),
        'Paquetes esperados': int(r.paquetes_esperados.sum()),
        'PDR (%)': 100 * cap.sum() / r.paquetes_esperados.sum(),
        'Minutos con calidad >= 90 %': 100 * (full.calidad_pct >= 90).mean(),
        'Minutos sin ningún paquete': int(sin.sum()),
        'Minutos sin paquetes por día': sin.sum() / (minutos / 1440),
        'Racha máx. sin paquetes (min)': int(sin.groupby(bl).sum().max()),
        'Reinicios del watchdog': len(wd),
        'Reinicios por día': len(wd) / (minutos / 1440),
        'MTBF (h) = periodo / reinicios': minutos / 60 / max(len(wd), 1),
        'TBF mediana (min)': tbf.median() if len(tbf) else np.nan,
    }
    # PDR por hora y día relativo, para la figura
    h = full[['paquetes', 'paquetes_esperados']].fillna({'paquetes': 0}).resample('1h').sum()
    h['pdr'] = 100 * np.minimum(h.paquetes, h.paquetes_esperados) / h.paquetes_esperados.replace(0, np.nan)
    h['dia'] = (h.index - ini).total_seconds() / 86400
    series[nombre] = (h, (wd - ini).dt.total_seconds() / 86400, v['color'])

t = pd.DataFrame(filas).round(3).astype(object)
# pruebas de tasas (Poisson, condicional exacta): ¿la v3.2 tiene menos eventos por unidad de tiempo?
(k1, k2), (d1, d2) = list(filas), [filas[k]['Días analizados'] for k in filas]
for clave in ['Minutos sin ningún paquete', 'Reinicios del watchdog']:
    x1, x2 = filas[k1][clave], filas[k2][clave]
    p = stats.binomtest(x2, x1 + x2, d2 / (d1 + d2), alternative='less').pvalue
    t.loc[f'p (menos {clave.lower()} en v3.2)', [k1, k2]] = ['', f'{p:.1e}']
t.to_csv(os.path.join(SALIDA, 'tabla_confiabilidad_versiones.csv'), encoding='utf-8-sig')
pd.set_option('display.width', 200)
print(t.to_string())

# enlace de radio detallado de la v3.2 (tabla 'enlace', solo existe en la versión nueva)
v = VERSIONES[k2]
c = abrir(v['db'])
e = pd.read_sql(f"select * from enlace where ts_unix >= strftime('%s','{v['ini']}','utc') "
                f"and ts_unix < strftime('%s','{v['fin']}','utc')", c)
cols = ['validas', 'esperadas', 'danadas', 'sin_rastro', 'crc_fallos', 'crc_ruido', 'crc_con_copia',
        'perdidas', 'invalidas', 'errores_usb', 'reinicios']
en = e[cols].sum()
en['PDR de ranuras (%)'] = 100 * en.validas / en.esperadas
en['Ranuras con trama corrupta (%)'] = 100 * en.danadas / en.esperadas
en['Ranuras vacías (%)'] = 100 * en.sin_rastro / en.esperadas
en['Desvío de frecuencia medio (Hz)'] = e.error_freq_hz.mean()
en.to_csv(os.path.join(SALIDA, 'tabla_enlace_v32.csv'), encoding='utf-8-sig', header=['valor'])
print('\nEnlace v3.2:\n' + en.round(3).to_string())

# ---------------- figura ----------------
estilo(label=16, ticks=13, legend=12)
fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
for k, (nombre, (h, wd, color)) in enumerate(series.items()):
    a1.eventplot(wd, lineoffsets=k, linelengths=0.7, colors=color, linewidths=1.2)
    a2.plot(h.dia, h.pdr, color=color, lw=1.4, label=nombre)
a1.set_yticks([0, 1]); a1.set_yticklabels([f'{n.split(" (")[0]}\n(N = {filas[n]["Reinicios del watchdog"]})'
                                         for n in series], fontsize=12)
a1.set_ylim(-0.6, 1.6)
a1.set_title('(a) Watchdog restarts', fontsize=14, loc='left')
a1.grid(True, axis='x', linestyle=':', alpha=0.5)
a2.set_ylabel('Hourly PDR (%)'); a2.set_xlabel('Days since start of campaign')
a2.set_ylim(80, 101); a2.set_xlim(0, 10)
a2.set_title('(b) Packet delivery ratio (received / expected packets, hourly)', fontsize=14, loc='left')
a2.grid(True, linestyle=':', alpha=0.5); a2.legend(loc='lower right')
plt.tight_layout()
plt.savefig(os.path.join(SALIDA, 'Figure_11_Reliability_Versions.pdf'), bbox_inches='tight')
print(' -> Figure_11_Reliability_Versions.pdf')
for con in _conexiones.values():
    con.close()
shutil.rmtree(tmp, ignore_errors=True)
