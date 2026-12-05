@echo off
rem Regenera las figuras y tablas de la campana de noviembre (ventana 7-16 nov)
cd /d "%~dp0scripts"
set PYTHONIOENCODING=utf-8
set W=--desde=2026-11-07 00:05
set H=--hasta=2026-11-17 00:00
py fig_perfiles_multidia.py ..\datos\sdr_5min ..\resultados "%W%" "%H%" "--oficial=..\datos\oficial\weatherlink_2026-11-01_a_23.csv" "--version=Version 2"
py disponibilidad.py ..\datos\sdr_5min ..\resultados "%W%" "%H%"
py correlacion_oficial.py ..\datos\sdr_5min ..\datos\oficial\weatherlink_2026-11-01_a_23.csv ..\resultados\correlacion --filtrar "%W%" "%H%" "--version=Version 2"
py mttr_log.py ..\datos\log\davis_monitor_2026-11-06_a_17.log
pause
