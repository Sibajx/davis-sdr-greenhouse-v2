# Segunda campaña de validación (noviembre 2026) — datos y scripts del manuscrito de la Version 2

*English summary: data, scripts and figures of the second validation campaign (7–16 November
2026) of the SDR receiver (davis_monitor 2.2 + rtldavis-crc, "Version 2" in the manuscript, a new article in the submission process)
against the official Davis Vantage Pro2 archive (WeatherLink). Run `correr.bat` (Windows) or
the commands below with Python ≥ 3.10, pandas, numpy, scipy and matplotlib.*

## Contenido

| Carpeta | Qué hay |
|---|---|
| `datos/sdr_5min/` | Exportación del receptor SDR a 5 min (6–23 nov). Cada fila resume el intervalo que **termina** en `Fecha_Hora`. |
| `datos/oficial/` | Archivo oficial de la consola Davis exportado de WeatherLink (°F, in, mph; cada 30 min; 1–23 nov). |
| `datos/log/` | Log del servicio `davis_monitor` del 6 al 17 nov (reinicios del watchdog, errores USB, resincronización). |
| `scripts/` | Scripts de análisis (Python). |
| `resultados/` | Tablas CSV y figuras PDF que generan los scripts para la ventana 7–16 nov. |
| `figuras/` | Todas las figuras de la campaña en PNG y PDF vectorial. |
| `documento/` | Documento resumen de la campaña (PDF, en español). |

Ventana analizada: solo días completos, **2026-11-07 00:05 → 2026-11-17 00:00** (10 días).

## Cómo reproducir

```bat
cd scripts
set W=--desde=2026-11-07 00:05
set H=--hasta=2026-11-17 00:00
py fig_perfiles_multidia.py ..\datos\sdr_5min ..\resultados "%W%" "%H%" "--oficial=..\datos\oficial\weatherlink_2026-11-01_a_23.csv" "--version=Version 2"
py disponibilidad.py ..\datos\sdr_5min ..\resultados "%W%" "%H%"
py correlacion_oficial.py ..\datos\sdr_5min ..\datos\oficial\weatherlink_2026-11-01_a_23.csv ..\resultados\correlacion --filtrar "%W%" "%H%"
py mttr_log.py ..\datos\log\davis_monitor_2026-11-06_a_17.log
```

`correlacion_oficial.py` reproduce exactamente las tablas de `resultados/correlacion`.

`confiabilidad_versiones.py` (comparación Version 1 vs Version 2) y `analisis_extra.py`
(anexos E1–E6) leen las bases SQLite internas del servicio (`eventos_davis.db`,
`historico_v23_migrado.db`, ~85 MB), que no se suben al repositorio por tamaño; sus
resultados están en `resultados/confiabilidad` y `resultados/analisis_extra`. Las bases
están disponibles a petición de los autores.

## Cifras principales (7–16 nov, Version 2)

- 480 pares con la estación oficial: temperatura MAE 0.154 °C (r = 0.999), humedad MAE 0.39 %.
- PDR por minuto 99.09 % (Version 1: 98.93 %); PDR por ranura 98.90 %.
- 4 reinicios del watchdog en 10 días (Version 1: 95 en 6 días); 12 min sin paquetes.
- MTTR (falla → rtldavis reiniciado) 2.01 s; hasta el primer paquete válido 71 s de media
  (20 eventos: 4 del watchdog y 16 errores USB del dongle).
- Almacenamiento: base SQLite propia de davis_monitor (modo WAL, lotes cada 15 s) + CSV diario;
  la Version 2 no usa WeeWX.
