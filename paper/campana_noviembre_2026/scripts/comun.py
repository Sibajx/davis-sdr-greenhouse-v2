"""
Funciones comunes del estudio SDR (servicio propio) vs Davis oficial (WeatherLink/WiFiLogger).

Reproduce la metodología del manuscrito (carpeta "datos buenos"):
  - estilo IJSAMI (Times, PDF vectorial, etiquetas en inglés)
  - corrección del desfase de reloj por barrido de lag (mínimo MSE en temperatura)
  - emparejamiento merge_asof (instantáneo ±5 min / promedio 30 min ±2 min)
  - MAE, RMSE, Bias, r, R², pendiente, intercepto, Bland-Altman (bias ± 1.96·SD)

Novedad respecto al estudio anterior:
  - detección de datos CONGELADOS: el servicio escribe un registro por minuto
    aunque no llegue RF; cuando falla el receptor repite el último valor.
    Se marcan como inválidas las rachas de >= RACHA_MIN registros idénticos.
"""
import glob
import os

import matplotlib as mpl
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from scipy import stats

RACHA_MIN = 5          # registros idénticos seguidos (≈5 min) => receptor sin datos nuevos
VARS_SDR = ['Temp_C', 'Humedad_%', 'Viento_kmh', 'Direccion_Grados', 'Rafaga_kmh',
            'Lluvia_mm_h', 'Hoja_0_15', 'Indice_UV', 'Radiacion_W_m2']


def estilo(label=22, ticks=18, legend=16):
    mpl.rcParams['font.family'] = 'serif'
    mpl.rcParams['font.serif'] = ['Times New Roman', 'Nimbus Roman No9 L',
                                   'Liberation Serif', 'Nimbus Roman', 'Times']
    mpl.rcParams['mathtext.fontset'] = 'stix'
    mpl.rcParams['axes.labelsize'] = label
    mpl.rcParams['xtick.labelsize'] = ticks
    mpl.rcParams['ytick.labelsize'] = ticks
    mpl.rcParams['legend.fontsize'] = legend
    mpl.rcParams['pdf.fonttype'] = 42


# ----------------------------------------------------------------------------
# CARGA
# ----------------------------------------------------------------------------
# Formato v2 del servicio (davis_minuto_*.csv: promedios de 5 min, NaN si no hubo RF)
MAPA_V2 = {'Temperatura (°C)': 'Temp_C', 'Humedad relativa (%)': 'Humedad_%',
           'Punto de rocío (°C)': 'Rocio_C', 'Déficit de presión de vapor (kPa)': 'VPD_kPa',
           'Viento promedio (km/h)': 'Viento_kmh', 'Ráfaga máxima (km/h)': 'Rafaga_kmh',
           'Radiación solar (W/m²)': 'Radiacion_W_m2', 'Índice UV (UVI)': 'Indice_UV'}


def cargar_sdr(carpeta, patron='historial_davis_*.csv', marcar_congelados=True):
    """Acepta una carpeta con historial_davis_*.csv (v1, por minuto) o una carpeta /
    archivo davis_minuto_*.csv (v2, promedios de 5 min). Devuelve columnas estándar."""
    if os.path.isfile(carpeta):
        archivos = [carpeta]
    else:
        archivos = sorted(glob.glob(os.path.join(carpeta, patron))) or \
                   sorted(glob.glob(os.path.join(carpeta, 'davis_minuto_*.csv')))
    if not archivos:
        raise FileNotFoundError(f'No hay datos SDR en {carpeta}')
    df = pd.concat([pd.read_csv(a, encoding='utf-8-sig') for a in archivos], ignore_index=True)
    df = df.rename(columns=MAPA_V2)
    for c in ['Rocio_C', 'VPD_kPa']:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    df['Fecha_Hora'] = pd.to_datetime(df['Fecha_Hora'], format='mixed')
    for c in VARS_SDR:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    df = (df.dropna(subset=['Fecha_Hora']).sort_values('Fecha_Hora')
            .drop_duplicates('Fecha_Hora').reset_index(drop=True))
    df['congelado'] = marcar_rachas(df) if marcar_congelados else False
    return df, archivos


def leer_args(argv):
    """Separa argumentos posicionales de las opciones --desde=AAAA-MM-DD[ HH:MM] / --hasta=...
    (ventana de análisis, p. ej. solo los días completos) y banderas como --filtrar."""
    pos, op = [], {}
    for a in argv[1:]:
        if a.startswith('--'):
            k, _, v = a[2:].partition('=')
            op[k] = v or True
        else:
            pos.append(a)
    desde = pd.Timestamp(op['desde']) if isinstance(op.get('desde'), str) else None
    hasta = pd.Timestamp(op['hasta']) if isinstance(op.get('hasta'), str) else None
    return pos, op, desde, hasta


def recortar(df, col, desde=None, hasta=None):
    if desde is not None:
        df = df[df[col] >= desde]
    if hasta is not None:
        df = df[df[col] <= hasta]
    return df.reset_index(drop=True)


def marcar_rachas(df, n_min=RACHA_MIN):
    """True en los registros que pertenecen a una racha de >= n_min filas idénticas
    (excepto la primera fila de la racha, que sí fue un dato nuevo)."""
    cols = [c for c in VARS_SDR if c in df]
    v = df[cols]
    igual = v.eq(v.shift()).all(axis=1) & v.notna().all(axis=1)
    grupo = (~igual).cumsum()
    largo = grupo.map(grupo.value_counts())
    return (largo >= n_min) & igual


#   variable: (mínimo físico, máximo físico, desviación máx. vs mediana móvil 61 min)
QC_LIMITES = {'Temp_C': (-5, 50, 5.0), 'Humedad_%': (1, 100, 25.0),
              'Viento_kmh': (0, 150, 40.0), 'Rafaga_kmh': (0, 150, 60.0)}


def paso_min(df):
    """Periodo de muestreo típico en minutos (1 en v1, 5 en v2)."""
    return max(1.0, df['Fecha_Hora'].diff().dt.total_seconds().median() / 60)


def qc_picos(df, ventana_min=61):
    """Control de calidad por variable (rango físico + prueba de picos contra la
    mediana móvil centrada de ~61 min: 61 filas en datos de 1 min, 13 en datos de 5 min).
    Devuelve un DataFrame booleano: True = valor inválido."""
    filas = int(round(ventana_min / paso_min(df))) | 1
    cols = [c for c in QC_LIMITES if c in df]
    malos = pd.DataFrame(False, index=df.index, columns=cols)
    for c in cols:
        lo, hi, dev = QC_LIMITES[c]
        x = df[c].where(~df['congelado'])
        med = x.rolling(filas, center=True, min_periods=max(3, filas // 6)).median()
        malos[c] = ((x < lo) | (x > hi) | ((x - med).abs() > dev)).fillna(False)
    return malos


def sdr_limpio(df):
    """Copia con NaN en: registros congelados (todas las variables) y picos (por variable)."""
    out = df.copy()
    vars_ = [c for c in VARS_SDR if c in out]
    out.loc[out['congelado'], vars_] = np.nan
    malos = qc_picos(df)
    for c in malos:
        out.loc[malos[c], c] = np.nan
    return out, malos


def cargar_weatherlink(archivo):
    """Exportación de WeatherLink / WiFiLogger (°F, mph, MM/DD/YYYY)."""
    df = pd.read_csv(archivo, encoding='utf-8-sig')
    df = df[df['Date'].astype(str).str.match(r'\d{1,2}/\d{1,2}/\d{4}')].copy()
    df['Datetime'] = pd.to_datetime(df['Date'] + ' ' + df['Time'], format='%m/%d/%Y %H:%M')
    for c in ['Temp Out', 'Out Hum', 'Solar Rad.', 'UV Index', 'Wind Speed', 'Hi Speed', 'BAR']:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    df['Temp_C_Wifi'] = (df['Temp Out'] - 32) * 5.0 / 9.0
    return df.sort_values('Datetime').reset_index(drop=True)


# ----------------------------------------------------------------------------
# ALINEACIÓN Y MÉTRICAS (idénticas al manuscrito)
# ----------------------------------------------------------------------------
def encontrar_desfase_minutos(t_ref, y_ref, t_test, y_test, freq='1min', max_lag_min=180, paso_min=1):
    s_ref = pd.Series(np.asarray(y_ref, float), index=pd.DatetimeIndex(t_ref)).sort_index()
    s_test = pd.Series(np.asarray(y_test, float), index=pd.DatetimeIndex(t_test)).sort_index()
    inicio, fin = max(s_ref.index.min(), s_test.index.min()), min(s_ref.index.max(), s_test.index.max())
    rejilla = pd.date_range(inicio.ceil('min'), fin.floor('min'), freq=freq)

    def a_rejilla(s, hueco_max=pd.Timedelta('35min')):
        s = s.dropna()
        out = s.reindex(s.index.union(rejilla)).interpolate(method='time').reindex(rejilla)
        # no inventar datos dentro de huecos: NaN si las muestras vecinas distan > hueco_max
        idx = s.index.values
        k = np.searchsorted(idx, rejilla.values)
        prev = idx[np.clip(k - 1, 0, len(idx) - 1)]
        nxt = idx[np.clip(k, 0, len(idx) - 1)]
        exacto = idx[np.clip(k, 0, len(idx) - 1)] == rejilla.values
        malo = ((nxt - prev) > hueco_max.to_timedelta64()) & ~exacto
        out[malo] = np.nan
        return out

    r, t = a_rejilla(s_ref), a_rejilla(s_test)
    mejor_lag, mejor_err, curva = 0, np.inf, {}
    for lag in range(-max_lag_min, max_lag_min + 1, paso_min):
        comb = pd.concat([r, t.shift(lag)], axis=1).dropna()
        if len(comb) < 30:
            continue
        err = np.mean((comb.iloc[:, 0] - comb.iloc[:, 1]) ** 2)
        curva[lag] = err
        if err < mejor_err:
            mejor_err, mejor_lag = err, lag
    encontrar_desfase_minutos.curva = pd.Series(curva, name='MSE')   # para documentar el mínimo
    return mejor_lag


def metricas(davis, sdr):
    davis, sdr = np.asarray(davis, float), np.asarray(sdr, float)
    d = sdr - davis
    r, p = stats.pearsonr(davis, sdr)
    reg = stats.linregress(davis, sdr)
    sd = np.std(d, ddof=1)
    return {'MAE': np.mean(np.abs(d)), 'RMSE': np.sqrt(np.mean(d ** 2)), 'Bias': d.mean(),
            'SD_dif': sd, 'LoA_inf': d.mean() - 1.96 * sd, 'LoA_sup': d.mean() + 1.96 * sd,
            'r': r, 'p': p, 'R2': reg.rvalue ** 2, 'pendiente': reg.slope,
            'intercepto': reg.intercept, 'N': len(d)}


def formatear_eje_fechas(ax, fig, dias):
    if dias <= 7:
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=12))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d\n%H:%M'))
    else:
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=1 if dias <= 10 else 2))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
    fig.autofmt_xdate(rotation=0, ha='center')
