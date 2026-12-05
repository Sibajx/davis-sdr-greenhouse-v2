"""Estadística por fase de la campaña de junio (tabla_fases_junio.csv)."""
import re, sys
import numpy as np, pandas as pd
from scipy import stats
from comun import cargar_sdr, sdr_limpio
sys.stdout.reconfigure(encoding='utf-8')
LOG, CSV, OUT = '../../nuevos/davis_monitor.log', '../../nuevos', '../figuras/tabla_fases_junio.csv'
FASES = {'Fase A: 11-18 jun (v1, continua)': ('2026-06-11 11:38', '2026-06-18 15:00'),
         'Fase B: 23-25 jun (v1.0, watchdog multinivel)': ('2026-06-23 13:46', '2026-06-25 11:22')}
rx = re.compile(r'^(\S+ \S+),\d+ \[WARNING\] MainThread: Watchdog (Nivel [\d.]+|SDR activado)')
ev = pd.Series(sorted(pd.Timestamp(m.group(1)) for l in open(LOG, encoding='utf-8', errors='ignore')
                      if (m := rx.match(l))))
df, _ = cargar_sdr(CSV); lim, picos = sdr_limpio(df)
filas = {}
for nom, (a, b) in FASES.items():
    a, b = pd.Timestamp(a), pd.Timestamp(b)
    sel = (df.Fecha_Hora >= a) & (df.Fecha_Hora <= b)
    minutos = (b - a).total_seconds() / 60
    e = ev[(ev >= a) & (ev <= b)]; tbf = e.diff().dt.total_seconds().dropna() / 60
    wb = stats.weibull_min.fit(tbf[tbf > 0], floc=0) if len(tbf) > 2 else (np.nan, 0, np.nan)
    d = df.Fecha_Hora[sel].diff().dt.total_seconds(); d = d[(d > 0) & (d <= 300)]
    filas[nom] = {'Duración (h)': round(minutos / 60, 1), 'Registros CSV': int(sel.sum()),
                  'Cobertura (%)': round(100 * sel.sum() / minutos, 2),
                  'Registros válidos (% del periodo)': round(100 * lim.Temp_C[sel].notna().sum() / minutos, 2),
                  'Congelados': int(df.congelado[sel].sum()), 'Picos QC': int(picos[sel].any(axis=1).sum()),
                  'Eventos watchdog': len(e), 'MTBF (min)': round(tbf.mean(), 2),
                  'TBF mediana (min)': round(tbf.median(), 2),
                  'Weibull beta': round(wb[0], 3), 'Weibull eta (min)': round(wb[2], 2),
                  'Jitter σ (s)': round(d.std(), 3), 'Intervalo medio (s)': round(d.mean(), 3)}
t = pd.DataFrame(filas); t.to_csv(OUT, encoding='utf-8-sig'); print(t.to_string())
