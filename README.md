<p align="center">
  <img src="docs/img/banner.png" alt="davis-sdr-greenhouse: low-cost SDR telemetry for a solar greenhouse dryer" width="100%">
</p>

<p align="center">
  <b>A low-cost radio dongle that listens to a Davis weather station and turns it into a live web dashboard.</b><br>
  Raspberry Pi 5 · RTL-SDR · 915 MHz · Python standard library only
</p>

<p align="center">
  <a href="https://github.com/Sibajx/davis-sdr-greenhouse-v2/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/Sibajx/davis-sdr-greenhouse-v2/actions/workflows/tests.yml/badge.svg"></a>
  <a href="CHANGELOG.md"><img alt="Version" src="https://img.shields.io/badge/version-2.3.0-0e7490?style=flat-square"></a>
  <a href="pyproject.toml"><img alt="Python" src="https://img.shields.io/badge/python-%E2%89%A53.9_stdlib_only-3776ab?style=flat-square&logo=python&logoColor=white"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-f59e0b?style=flat-square"></a>
  <a href="https://github.com/Sibajx/davis-sdr-greenhouse"><img alt="Version 1.0" src="https://img.shields.io/badge/Version_1.0-IJSAMI_Vol._20,_2026-64748b?style=flat-square"></a>
</p>

<p align="center">
  <img alt="PDR" src="https://img.shields.io/badge/packet_delivery-99.09%25-22c55e?style=for-the-badge">
  <img alt="MTBF" src="https://img.shields.io/badge/MTBF-60_h_(v1:_1.5_h)-22c55e?style=for-the-badge">
  <img alt="Temperature MAE" src="https://img.shields.io/badge/temperature_MAE-0.154_°C-2dd4bf?style=for-the-badge">
  <img alt="r" src="https://img.shields.io/badge/r_(temperature)-0.999-2dd4bf?style=for-the-badge">
</p>

<p align="center">
  <a href="https://davis.s-dev.win"><b>🌐 Live dashboard</b></a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-the-dashboard">Dashboard</a> ·
  <a href="#-experimental-results-nov-716-2026">Results</a> ·
  <a href="#-what-changed-from-version-10">What changed</a> ·
  <a href="#-quick-start--reproducibility">Quick start</a> ·
  <a href="#-how-to-cite">Cite</a>
</p>

---

A low-cost SDR edge receiver that decodes the 915 MHz radio telemetry of a Davis Vantage Pro 2 weather station on a Raspberry Pi 5. It stores the data locally and serves it through a real-time web dashboard for monitoring a greenhouse drying system.

<table>
<tr>
<td width="33%" valign="top">

### 📡 Listens
The station's outdoor unit already broadcasts every 2.5 s. An RTL-SDR dongle picks that up — **no console, no logger, no cables to the field**.

</td>
<td width="33%" valign="top">

### 🧮 Decodes
Temperature, humidity, dew point, VPD, wind, gusts, rain, solar radiation and UV, checked by CRC and averaged like the Davis console.

</td>
<td width="33%" valign="top">

### 📊 Shows
A web dashboard with live readings, history, a reception/CRC monitor, Davis-style averages, exports and Telegram alerts.

</td>
</tr>
</table>

> [!NOTE]
> This is the **main repository** of the project. **Version 2** is the system in continuous operation. **Version 1.0** is the software behind the published article and lives in [Sibajx/davis-sdr-greenhouse](https://github.com/Sibajx/davis-sdr-greenhouse), frozen as the reference for that paper.

---

## ⚙️ How it works

```mermaid
flowchart LR
  ISS["🌦️ Davis Vantage Pro 2 ISS<br/>915 MHz FHSS"] -. "radio, every 2.5625 s" .-> SDR["📻 RTL-SDR<br/>Nooelec SMArt v5"]
  subgraph PI["🍓 Raspberry Pi 5"]
    SDR --> RTL["rtldavis 0.15<br/>+ CRC patch"]
    RTL --> MON["davis_monitor<br/>decode · validate · average"]
    MON --> CSV[("per-minute CSV")]
    MON --> DB[("SQLite WAL")]
    WD["🐕 two-phase watchdog"] -. supervises .-> RTL
    DB --> WEB["davis_web<br/>stdlib server + ECharts"]
  end
  MON --> TG["📨 Telegram alerts"]
  DB --> BK["🔒 daily backups<br/>+ encrypted off-site copy"]
  WEB --> U["💻 Browser"]
```

### The watchdog that took MTBF from 1.5 h to 60 h

```mermaid
stateDiagram-v2
  direction LR
  [*] --> Synchronizing: start rtldavis
  Synchronizing --> Synchronized: first valid frame
  Synchronizing --> Restart: 150 s without frames
  Synchronized --> Synchronized: frames keep arriving
  Synchronized --> Restart: 90 s without frames
  Synchronizing --> Restart: USB lost (immediate)
  Synchronized --> Restart: USB lost (immediate)
  Restart --> Synchronizing: ~2 s
```

<sub>Version 1.0 restarted after 30 s of silence and cut rtldavis's 135 s synchronization window: that alone caused most of its restarts.</sub>

---

## 🖥️ The dashboard

<p align="center">
  <img src="docs/img/panel-historico-oscuro.png" alt="Dashboard, History view, Nov 10-12 2026" width="100%">
  <br><sub><b>History</b> · three real days of the November campaign: pick a period and the variables, every chart updates by itself.</sub>
</p>

<details>
<summary><b>📈 All the charts of those three days</b></summary>
<p align="center"><img src="docs/img/panel-graficas.png" alt="Humidity, VPD, wind, solar radiation and UV charts" width="100%"></p>
</details>

| View | What you get | Access |
|---|---|---|
| ● **Live** | Cards refreshed every 5 s and trends every minute | Public |
| ◷ **History** | Any period, any recorded variable, automatic resolution | Public |
| 📡 **Reception** | Valid, damaged and missing transmissions, CRC failures, USB faults | Public |
| ∑ **Davis averages** | 30-min retrospective mean, the method validated in the Version 1.0 article | Login |
| ⬇ **Downloads** | CSV / TXT / PNG export | Login |
| 👥 **Users** | Accounts, roles and audit log | Admin |

---

## 📄 Validation campaign (Version 2)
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

```mermaid
xychart-beta
  title "Watchdog restarts per day (lower is better)"
  x-axis ["Version 1.0", "Version 2"]
  y-axis "restarts / day" 0 --> 18
  bar [15.8, 0.4]
```

<table>
<tr>
<td width="50%"><img src="paper/campana_noviembre_2026/figuras/PNG/01_Figure_3_Temperature_MultiDay.png" alt="Temperature, SDR vs official station"><br><sub>Temperature: SDR vs official station</sub></td>
<td width="50%"><img src="paper/campana_noviembre_2026/figuras/PNG/16_Figure_11_Reliability_Versions.png" alt="Reception reliability, Version 1.0 vs Version 2"><br><sub>Reception reliability: Version 1.0 vs Version 2</sub></td>
</tr>
<tr>
<td width="50%"><img src="paper/campana_noviembre_2026/figuras/PNG/04_Figure_6_Solar_MultiDay.png" alt="Solar radiation, SDR vs official station"><br><sub>Solar radiation</sub></td>
<td width="50%"><img src="paper/campana_noviembre_2026/figuras/PNG/09_Figure_2_Bland_Altman.png" alt="Bland-Altman agreement"><br><sub>Bland–Altman agreement</sub></td>
</tr>
</table>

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

| | Part | Role |
|---|---|---|
| 🍓 | **Raspberry Pi 5** | Runs the receiver, database and dashboard |
| 📻 | **Nooelec NESDR SMArt v5** (RTL2832U / R820T2) | Listens to the 915 MHz ISM band |
| 🌦️ | **Davis Vantage Pro 2 ISS** (US 915 MHz) | The weather station itself |
| 🧩 | **rtldavis 0.15** (lheijst fork) + CRC patch in [`deploy/rtldavis/`](deploy/rtldavis/) | Demodulates the frequency-hopping signal |

---

## 🧩 Architecture

```text
davis_monitor/   📡 receiver: runs and supervises rtldavis, decodes, stores CSV + SQLite, Telegram alerts
davis_web/       🖥️ web dashboard (Python standard library server + local ECharts)
davis            🚀 launcher: services + text UI
tests/           ✅ 94 automated tests (CI on GitHub Actions)
deploy/          ⚙️ systemd units, installers, Cloudflare Tunnel, udev rule, rtldavis CRC patch
docs/            📚 full guide, technical report, roadmap (Spanish)
paper/           📄 Version 2 validation campaign: data, scripts, figures, tables
```

<details>
<summary><b>More detail</b></summary>

* **Receiver:**
  * per-minute CSV (averages, extremes, dew point, VPD, vector wind direction, link quality);
  * SQLite in WAL mode with batched writes;
  * daily verified backups, with an optional encrypted off-site copy (Cloudflare R2, retention-locked).
* **Dashboard:**
  * public pages: live readings, history, and a reception/CRC monitor;
  * with login: Davis-console averaging (30-min retrospective mean, the method validated in the Version 1.0 article) and CSV/TXT/PNG export.
  * Includes accounts, roles and an audit log.
* **No external dependencies:** Python ≥ 3.9 standard library only. matplotlib is optional, used only for PNG export.

</details>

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

## 🌱 Part of Solarsys

This receiver feeds the outdoor weather into **[Solarsys](https://github.com/Sibajx/solarsys)**, the monitoring and control system for the solar fruit dryers of the FASBIT project.

---

## 📚 How to cite
If you use this software, cite this repository (see [`CITATION.cff`](CITATION.cff)). A Version 2 article is in preparation; its reference will be added here once published. For the architecture and the first validation, also cite the Version 1.0 article:

> Juárez-Rosales, M. U., Ramírez-Sibaja, A., Cruz-Martínez, M. S., Nicolas-Bautista, H. D., Sánchez-Domínguez, D., & Hernández-Flores, O. A. (2026). A Low-Cost SDR-Based Edge IoT Architecture for Real-Time Decoding of Weather Telemetry in Cyber-Physical Greenhouse Drying Systems. *International Journal of Sustainable Agricultural Management and Informatics*, 20. Code and data: [Sibajx/davis-sdr-greenhouse](https://github.com/Sibajx/davis-sdr-greenhouse) (Version 1.0).

## 📜 License
MIT, same authors as Version 1.0 — see [LICENSE](LICENSE). Includes Apache ECharts (Apache 2.0, see [NOTICE](NOTICE)).
