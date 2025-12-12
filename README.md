# GBM Portfolio USA Tracker (Medallion + Reporte diario)

Un tracker **personal** para portafolio de **GBM Trading USA**: tú depositas el Excel diario en una carpeta, corres un comando y obtienes:

- **Medallion storage**: `landing → bronze → silver → gold`
- **Tablas en Parquet/CSV** listas para **Tableau / Power BI**
- **Reporte HTML** bonito (KPIs + allocation + movers + warnings)
- **FX automático USD→MXN** (sin API key)

> Disclaimer rápido: esto es para tracking / analítica. No es recomendación financiera.

---

## Por qué existe

GBM te da el snapshot del portafolio, pero:
- no te arma histórico limpio,
- no separa datos raw vs “curados”,
- y no te deja BI-ready sin chamba extra.

Esta herramienta hace ese puente: **Excel diario → dataset histórico → KPIs → reporte**.

---

## Qué soporta (hoy)

✅ Portafolio **USA** (un portfolio a la vez)  
✅ Excel con secciones: **“Mercado de Capitales USA”** y **“Liquidez”**  
✅ PnL total, PnL diario (ajustado por cashflows), allocation, movers  
✅ “Sandbox check” (ej. sandbox debe estar entre **5% y 10%**)  
✅ FX USD→MXN automático (con caché en `silver/fx_rates`)  
✅ “Facts” acumuladas para BI en `gold/_facts/`

---

## Arquitectura Medallion (qué guarda cada capa)

**Landing (raw)**
- Copia intacta del XLSX diario
- `manifest.json` con metadata (fecha, hash, etc.)

**Bronze (extract)**
- Extrae tablas crudas del Excel:
  - `holdings_raw` (posiciones)
  - `cash_raw` (liquidez)

**Silver (clean/canonical)**
- Tipos normalizados y columnas estándar:
  - `quantity`, `avg_cost`, `price`, `market_value`, `cost_basis`
  - `unrealized_pnl`, `unrealized_pnl_pct`, `weight`
  - `var_day_pct`, `var_hist_pct`
- Cash como fila `ticker=CASH`

**Gold (kpis + facts + warnings)**
- `daily_summary`: valor total, equity/cash, aportaciones, PnL, returns, FX, etc.
- `allocation`: pesos por ticker
- `top_movers`: top 10 por `% var día`
- `warnings`: por ejemplo sandbox fuera de rango
- `_facts/`: tablas acumuladas para BI

---

## Requisitos

- Python **3.9+**
- Dependencias (incluye Parquet): ver `requirements.txt`

Instalación:

```bash
pip install -r requirements.txt
```

---

## Input diario (lo que tú haces)

### 1) Exporta el Excel desde GBM
El Excel debe traer las secciones (tal cual en primera columna):

- `Mercado de Capitales USA`
- `Liquidez`

> Si un día GBM cambia el formato/títulos, ajusta el parser en:  
`src/gbm_portfolio/bronze.py` (función `_find_row_idx`).

### 2) Nombra el archivo así
Formato esperado:

```
GBM_yyyy_MM_dd.xlsx
```

Ejemplo:

```
GBM_2025_12_11.xlsx
```

La fecha se infiere con el regex configurado en `config.yml`:

```yml
filename_date_regex: 'GBM_(\d{4})_(\d{2})_(\d{2})'
```

### 3) Déjalo en la dropzone
Por default:

```
./dropzone/
```

---

## Cómo correr el pipeline

### Opción A (normal)
Toma el archivo más reciente en `dropzone/`:

```bash
python run.py --config config.yml
```

### Opción B (especificar archivo)
```bash
python run.py --config config.yml --file ./dropzone/GBM_2025_12_11.xlsx
```

### Opción C (override de fecha)
Por si el archivo viene mal nombrado:

```bash
python run.py --config config.yml --file ./dropzone/archivo.xlsx --asof 2025-12-11
```

### Opción D (reprocesar)
Si ya procesaste esa fecha y quieres recalcular:

```bash
python run.py --config config.yml --force
```

---

## Configuración (`config.yml`)

Campos principales:

- `portfolio_id`: ID lógico del portafolio (ej. `gbm_usa`)
- `base_currency`: moneda base de tu Excel (en tu caso USD)
- `report_currency`: `USD` o `MXN` (para el HTML)
- `dropzone_dir`, `data_dir`, `templates_dir`, `inputs_dir`: rutas del proyecto
- `ticker_groups`: define `core` vs `sandbox`
- `sandbox_weight_min/max`: rango permitido de sandbox
- `focus_tickers`: tickers que siempre quieres destacar en el reporte
- `fx`: config del proveedor de tipo de cambio
- `output`: si prefieres Parquet, CSV, o ambos

### Modo offline (sin internet)
Usa `config_offline.yml` (trae un `manual_rate` fijo):

```bash
python run.py --config config_offline.yml
```

---

## Cashflows (CLAVE para “inversión propia vs ganancia”)

El Excel NO trae tu historial de depósitos/retiros de forma confiable para analítica.  
Por eso existe `inputs/cashflows.csv`.

**Archivo:** `inputs/cashflows.csv`

**Columnas:**
- `date` (YYYY-MM-DD)
- `type` (`deposit` | `withdrawal`)
- `amount` (número, sin símbolos)
- `currency` (`USD` | `MXN`)
- `notes` (opcional)

**Ejemplo:**
```csv
date,type,amount,currency,notes
2025-12-01,deposit,300.00,USD,Initial deposit
2025-12-14,deposit,350.00,USD,Monthly contribution
2026-01-10,withdrawal,100.00,USD,Cash out
```

**Reglas:**
- Depósitos suman (`+`)
- Retiros restan (`-`)
- Si está en MXN, se convierte a USD con el FX del día (`USD→MXN`)

> Tip pro: si haces aportación el mismo día del snapshot, la herramienta ajusta el **daily PnL** para no “confundir” aporte con ganancia.

---

## Targets (allocation objetivo) + bandas

**Archivo:** `inputs/targets.yml`

Esto es opcional, pero sirve para:
- validar si te estás yendo muy lejos de tu target,
- future-proof para rebalance.

Formato:

```yml
targets:
  SPY: 0.35
  VOO: 0.20
  QQQ: 0.15
  VT: 0.15
  XLF: 0.10
  XLV: 0.05

bands:
  default:
    min: 0.00
    max: 0.50
  sandbox:
    min: 0.00
    max: 0.05
```

Notas:
- Los targets deberían sumar **1.0**
- Las bandas todavía no disparan acciones automáticas; por ahora son para validaciones/reportes (roadmap).

---

## Outputs (dónde cae todo)

Estructura (por default):

```
data/
  landing/gbm_usa/as_of=YYYY-MM-DD/GBM_yyyy_MM_dd.xlsx
  bronze/gbm_usa/as_of=YYYY-MM-DD/{holdings_raw,cash_raw}.(parquet|csv)
  silver/gbm_usa/
    as_of=YYYY-MM-DD/{holdings,cash,positions}.(parquet|csv)
    cashflows/cashflows_usd.(parquet|csv)
    fx_rates/fx_rates.(parquet|csv)
  gold/gbm_usa/
    as_of=YYYY-MM-DD/{daily_summary,allocation,positions_enriched,top_movers,warnings}.(parquet|csv)
    _facts/{daily_summary,allocation}.(parquet|csv)
  reports/gbm_usa/report_gbm_usa_YYYY-MM-DD.html
```

### Para Tableau / Power BI
Conecta directo a:

- `data/gold/<portfolio_id>/_facts/daily_summary.parquet`
- `data/gold/<portfolio_id>/_facts/allocation.parquet`

Eso te da histórico sin que tengas que unir manualmente día por día.

---

## Scheduling diario (sin drama)

### Windows (Task Scheduler)
- Trigger: Daily (hora que quieras)
- Action:
  - Program: `python`
  - Arguments: `run.py --config config.yml`
  - Start in: ruta del repo

### Linux/macOS (cron)
Ejemplo a las 7pm:

```bash
0 19 * * * /usr/bin/python3 /path/to/repo/run.py --config /path/to/repo/config.yml
```

---

## Troubleshooting rápido

**“Section header not found”**
- GBM cambió el texto o estás en otra hoja.
- Solución: abre el Excel, confirma que en la primera columna exista:
  - `Mercado de Capitales USA`
  - `Liquidez`

**Daily PnL sale `null`**
- No hay snapshot anterior aún (es tu primer día) o no existe `silver/as_of=...` previo.

**FX falla**
- Sin internet o el proveedor no respondió.
- Solución: usa `config_offline.yml` o pon `fx.manual_rate`.

---

## Roadmap (cosas que vienen)
- Validaciones contra `targets.yml` (bandas por ticker)
- TWR / MWR (returns “de verdad” con cashflows)
- Soporte multi-portfolio (USA + BMV en configs separadas)
- Alerts (Slack/Telegram/email)

---

## Licencia
Pon la que tú quieras (MIT es lo típico si lo harás público).
