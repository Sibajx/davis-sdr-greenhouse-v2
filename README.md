# Davis Vantage Pro 2 Telemetry Decoding via RTL-SDR · Version 2

[![Tests](https://github.com/Sibajx/davis-sdr-greenhouse-v2/actions/workflows/tests.yml/badge.svg)](https://github.com/Sibajx/davis-sdr-greenhouse-v2/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-2.2.0-informational.svg)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-%E2%89%A53.9_stdlib_only-blue.svg)](pyproject.toml)
[![Paper](https://img.shields.io/badge/Paper_(Version_2)-draft_manuscript-orange.svg)](paper/campana_noviembre_2026/)
[![Version 1.0](https://img.shields.io/badge/Version_1.0-IJSAMI_Vol._20,_2026-lightgrey.svg)](https://github.com/Sibajx/davis-sdr-greenhouse)

A low-cost SDR edge receiver that decodes the 915 MHz radio telemetry of a Davis Vantage Pro 2 weather station on a Raspberry Pi 5. It stores the data locally and serves it through a real-time web dashboard for monitoring a greenhouse drying system.

This is the **main repository** of the project. **Version 2** is the system in continuous operation: corrected protocol decoding, a two-phase SDR watchdog, automatic recovery from USB faults, Davis-console style averaging and a web dashboard with user accounts. **Version 1.0** is the software behind the published article and lives in [Sibajx/davis-sdr-greenhouse](https://github.com/Sibajx/davis-sdr-greenhouse), frozen as the reference for that paper.

---

## 📄 Manuscript & validation campaign (Version 2)
* **Manuscript (draft):** *Low-Cost Radio Acquisition of Weather Telemetry for the Control of Solar Greenhouse Dryers*. A new article on Version 2, separate from the Version 1.0 article. The title and content may change before publication. © 2026 the authors, all rights reserved
* **Period:** November 7–16, 2026 (10 full days, 5-min records)
* **Reference:** official Davis Vantage Pro 2 console archive (WeatherLink, 30 min)
* **Data, scripts, figures and tables:** [`paper/campana_noviembre_2026/`](paper/campana_noviembre_2026/)
* **Campaign summary (PDF, Spanish):** [`documento/resumen_campana_noviembre.pdf`](paper/campana_noviembre_2026/documento/resumen_campana_noviembre.pdf)
* **Previous article (Version 1.0):** *A Low-Cost SDR-Based Edge IoT Architecture for Real-Time Decoding of Weather Telemetry in Cyber-Physical Greenhouse Drying Systems*, IJSAMI Vol. 20, 2026 (see [Version 1.0](https://github.com/Sibajx/davis-sdr-greenhouse))

---

## 📊 Experimental results (Nov 7–16, 2026)

### Accuracy against the official station (480 paired readings)

| Variable | MAE | RMSE | Bias | r |
| :--- | ---: | ---: | ---: | ---: |
| **Temperature** | 0.154 °C | 0.183 °C | +0.028 °C | 0.999 |
| **Relative humidity** | 0.39 % | 0.51 % | −0.05 % | 0.9995 |
| **Dew point** | 0.163 °C | 0.203 °C | +0.022 °C | 0.994 |
| **Solar radiation** (30-min average) | 2.68 W/m² | 8.11 W/m² | −0.44 W/m² | 0.9994 |
| **UV index** (30-min average) | 0.043 | 0.080 | +0.043 | 0.9999 |
| **Wind speed** (30-min average) | 0.41 km/h | 0.50 km/h | −0.06 km/h | 0.979 |

Instantaneous values, Bland–Altman limits and 30-min averages: [`resultados/correlacion/`](paper/campana_noviembre_2026/resultados/correlacion/).

### Reliability: Version 1.0 vs Version 2

Both versions measured with the same method, over the internal per-minute records of each campaign:

| Metric | Version 1.0 (Aug 29 – Sep 3) | **Version 2** (Nov 7–16) |
| :--- | ---: | ---: |
| Days analyzed | 6 | 10 |
| Packets received / expected | 198,462 / 197,846 | 332,791 / 331,201 |
| **Packet Delivery Ratio (PDR)** | 98.93 % | **99.09 %** |
| Minutes with ≥ 90 % link quality | 98.89 % | **99.56 %** |
| Minutes without any packet (per day) | 6.33 | **1.20** |
| **Watchdog restarts** | 95 (15.8 / day) | **4 (0.4 / day)** |
| **MTBF** | 1.5 h | **60 h** |
| MTTR (failure → receiver restarted) | 1.0 s (published) | 2.0 s |
| Records written / valid | — | 2,880 / 2,880 (100 %) |

Version 2 has fewer minutes without packets (p = 3.4 × 10⁻⁸) and fewer watchdog restarts (p = 2.0 × 10⁻³⁵) (exact conditional Poisson tests). Compared at the same 5-min resolution, the MAE drops 6 % for temperature, 20 % for solar radiation and 23 % for UV index ([`comparacion_versiones/`](paper/campana_noviembre_2026/resultados/comparacion_versiones/)).

The figures published for Version 1.0 (PDR 95.10 %, 95 watchdog interventions, MTTR 1.0 s) use that article's own method. See the [Version 1.0 repository](https://github.com/Sibajx/davis-sdr-greenhouse).

<p align="center">
  <img src="paper/campana_noviembre_2026/figuras/PNG/01_Figure_3_Temperature_MultiDay.png" width="49%" alt="Temperature, SDR vs official station, Nov 7-16">
  <img src="paper/campana_noviembre_2026/figuras/PNG/16_Figure_11_Reliability_Versions.png" width="49%" alt="Reception reliability, Version 1.0 vs Version 2">
</p>

All 22 figures (PNG and vector PDF): [`paper/campana_noviembre_2026/figuras/`](paper/campana_noviembre_2026/figuras/).

---

## 🔧 What changed from Version 1.0

The variables validated in the Version 1.0 article (temperature, humidity, solar radiation and UV index) decode **identically** in Version 2. All 270,517 frames of the first campaign were re-decoded with both versions; differences are ≤ 0.05, from rounding. Version 2 fixes problems outside those metrics:

* **SDR watchdog:** Version 1.0 restarted the receiver after 30 s without output and cut rtldavis's 135 s synchronization window. That caused most restarts and gaps. Version 2 uses two phases (150 s while synchronizing, 90 s once synchronized) and detects USB loss immediately.
* **Protocol:** transmitter ID and low-battery bits were read from the wrong bits (a low battery would have discarded every frame). Packet `0xE` is the rain counter, not leaf wetness. Rain rate is computed from the time between bucket tips. Frames that pass the CRC with impossible content are rejected.
* **CRC accounting:** a patch for rtldavis reports every frame dropped by the CRC. Each 2.5625 s transmission slot is then classified as valid, damaged or missing.

Details and evidence: [`docs/reporte_davis.md`](docs/reporte_davis.md) and the [CHANGELOG](CHANGELOG.md).

---

## 🛠️ Hardware requirements
* **Single board computer:** Raspberry Pi 5
* **SDR receiver:** Nooelec NESDR SMArt v5 (RTL2832U / R820T2)
* **Weather station:** Davis Vantage Pro 2 ISS (US 915 MHz ISM band)
* **Decoder:** rtldavis 0.15 (lheijst fork) + CRC patch in [`deploy/rtldavis/`](deploy/rtldavis/)

---

## 🧩 Architecture

```
davis_monitor/   receiver: runs and supervises rtldavis, decodes, stores CSV + SQLite, Telegram alerts
davis_web/       web dashboard (Python standard library server + local ECharts)
davis            launcher: services + text UI
tests/           80 automated tests (CI on GitHub Actions)
deploy/          systemd units, installers, Cloudflare Tunnel, udev rule, rtldavis CRC patch
docs/            full guide, technical report, roadmap (Spanish)
paper/           Version 2 validation campaign: data, scripts, figures, tables
```

* **Receiver:**
  * per-minute CSV (averages, extremes, dew point, VPD, vector wind direction, link quality);
  * SQLite in WAL mode with batched writes;
  * daily verified backups.
* **Dashboard:**
  * public pages: live readings, history, and a reception/CRC monitor;
  * with login: Davis-console averaging (30-min retrospective mean, the method validated in the Version 1.0 article) and CSV/TXT/PNG export.
  * Includes accounts, roles and an audit log.
* **No external dependencies:** Python ≥ 3.9 standard library only. matplotlib is optional, used only for PNG export.

---

## 🚀 Quick start & reproducibility
```bash
git clone https://github.com/Sibajx/davis-sdr-greenhouse-v2.git
cd davis-sdr-greenhouse-v2

# Run the test suite
python3 -m unittest discover -s tests -t .

# Receiver as a service (needs rtldavis in PATH and an RTL-SDR dongle)
sudo bash deploy/instalar_servicio.sh

# Dashboard on 127.0.0.1:8090
python3 -m davis_web admin crear <user>
sudo bash deploy/instalar_web.sh
```

To reproduce the campaign tables and figures, follow [`paper/campana_noviembre_2026/LEEME.md`](paper/campana_noviembre_2026/LEEME.md) (Python ≥ 3.10, pandas, numpy, scipy, matplotlib). Full installation and operation guide: [`docs/GUIA_COMPLETA.md`](docs/GUIA_COMPLETA.md).

---

## 📚 How to cite
If you use this software, cite this repository (see [`CITATION.cff`](CITATION.cff)). The Version 2 article is a draft manuscript (all rights reserved); its reference will be added here once published. For the architecture and the first validation, also cite the Version 1.0 article:

> Juárez-Rosales, M. U., Ramírez-Sibaja, A., Cruz-Martínez, M. S., Nicolas-Bautista, H. D., Sánchez-Domínguez, D., & Hernández-Flores, O. A. (2026). A Low-Cost SDR-Based Edge IoT Architecture for Real-Time Decoding of Weather Telemetry in Cyber-Physical Greenhouse Drying Systems. *International Journal of Sustainable Agricultural Management and Informatics*, 20. Code and data: [Sibajx/davis-sdr-greenhouse](https://github.com/Sibajx/davis-sdr-greenhouse) (Version 1.0).

## 📜 License
MIT, same authors as Version 1.0 — see [LICENSE](LICENSE). Includes Apache ECharts (Apache 2.0, see [NOTICE](NOTICE)).
