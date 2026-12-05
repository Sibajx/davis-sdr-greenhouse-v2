"""
Disponibilidad y calidad de datos del SDR solo a partir del CSV (sirve cuando no hay log).
Salidas: Figure_10_Data_Availability<suf>.pdf, tabla_disponibilidad_diaria<suf>.csv,
         tabla_calidad_datos<suf>.csv
Uso: py -3.13 disponibilidad.py <carpeta_o_csv_sdr> <salida> [sufijo]
"""
import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from comun import cargar_sdr, estilo, leer_args, paso_min, recortar, sdr_limpio

sys.stdout.reconfigure(encoding='utf-8')
estilo(label=20, ticks=16, legend=14)
POS, OP, DESDE, HASTA = leer_args(sys.argv)          # --desde / --hasta: ventana de análisis
FUENTE = POS[0] if len(POS) > 0 else '../../estudio_v2'
SALIDA = POS[1] if len(POS) > 1 else '../figuras_v2'
SUF = POS[2] if len(POS) > 2 else ''
os.makedirs(SALIDA, exist_ok=True)

df, _ = cargar_sdr(FUENTE)
if DESDE is not None or HASTA is not None:
    df = recortar(df, 'Fecha_Hora', DESDE, HASTA)
    print(f'Ventana de análisis: {DESDE} -> {HASTA}')
limpio, picos = sdr_limpio(df)
PASO = int(round(paso_min(df)))
RS = f'{PASO}min'
por_dia = 1440 // PASO

t0 = df.Fecha_Hora.min().floor('D')
t1 = (df.Fecha_Hora.max() + pd.Timedelta(RS)).ceil('D')     # incluye la última fila aunque caiga a las 00:00
rejilla = pd.date_range(t0, t1 - pd.Timedelta(RS), freq=RS)
m = df.set_index('Fecha_Hora')
escrito = m.resample(RS).size().reindex(rejilla, fill_value=0) > 0
valido = limpio.set_index('Fecha_Hora')['Temp_C'].resample(RS).count().reindex(rejilla, fill_value=0) > 0

dia = pd.DataFrame({'Valid data': valido.resample('1D').sum(),
                    'Receiver without RF / QC-rejected': (escrito & ~valido).resample('1D').sum(),
                    'Service offline': (~escrito).resample('1D').sum()})
dia_pct = 100 * dia / por_dia

dt = df.Fecha_Hora.diff().dt.total_seconds() / 60
huecos = dt[dt > PASO * 1.5]
v = df.drop(columns=['Fecha_Hora', 'congelado']).select_dtypes('number')
vacias = v.isna().all(axis=1)
ini, fin = df.Fecha_Hora.min(), df.Fecha_Hora.max()
posibles = int((fin - ini).total_seconds() / 60 / PASO) + 1
resumen = pd.Series({
    'Periodo CSV': f'{ini} -> {fin}',
    'Paso de muestreo (min)': PASO,
    'Registros escritos': len(df),
    'Registros posibles en el periodo': posibles,
    'Cobertura de escritura (%)': round(100 * len(df) / posibles, 2),
    'Registros vacíos (sin RF, escritos como NaN)': int(vacias.sum()),
    'Registros con dato válido': int(valido.sum()),
    'Disponibilidad válida (% del periodo)': round(100 * valido.sum() / posibles, 2),
    'Registros congelados (racha >=5 idénticos)': int(df.congelado.sum()),
    **{f'Picos QC {c}': int(picos[c].sum()) for c in picos},
    f'Huecos sin escritura > {PASO} min': len(huecos),
    'Hueco máximo (h)': round(huecos.max() / 60, 2) if len(huecos) else 0,
    'Días completos (100 % válido)': int((dia_pct['Valid data'] >= 99.99).sum()),
}, name='valor')
resumen.to_csv(os.path.join(SALIDA, f'tabla_calidad_datos{SUF}.csv'), encoding='utf-8-sig')
out = pd.concat([dia, dia_pct.round(1).add_suffix(' (%)')], axis=1); out.index = out.index.date
out.to_csv(os.path.join(SALIDA, f'tabla_disponibilidad_diaria{SUF}.csv'))
print(resumen.to_string()); print(out.iloc[:, 3:].to_string())

fig, ax = plt.subplots(figsize=(13, 5.5))
x = np.arange(len(dia_pct)); base = np.zeros(len(dia_pct))
estilos = {'Valid data': dict(color='seagreen'),
           'Receiver without RF / QC-rejected': dict(color='0.7'),
           'Service offline': dict(facecolor='white', edgecolor='0.45', hatch='///')}
for c in dia_pct.columns:
    ax.bar(x, dia_pct[c], bottom=base, width=0.8, label=c, linewidth=0.6, **estilos[c])
    base += dia_pct[c].values
for xi, val in zip(x, dia_pct['Valid data']):
    if val > 8:
        ax.text(xi, val / 2, f'{val:.0f}%', ha='center', va='center', fontsize=10, color='white', rotation=90)
ax.set_xticks(x); ax.set_xticklabels([d.strftime('%b %d') for d in dia_pct.index], rotation=45, ha='right')
ax.set_ylabel('Share of day (%)'); ax.set_ylim(0, 100)
ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.25), ncol=3, fontsize=13)
ax.grid(True, axis='y', linestyle=':', alpha=0.5)
plt.tight_layout()
plt.savefig(os.path.join(SALIDA, f'Figure_10_Data_Availability{SUF}.pdf'), bbox_inches='tight')
print(' -> Figure_10_Data_Availability' + SUF + '.pdf')
