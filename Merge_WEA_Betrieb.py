"""
WEA-Datensatzbereinigung NRW -- Bestandsanlagen
Zusammenfuehrung MaStR + LANUV

Ausgaben:
  WEA_Betrieb_NRW_clean_MMDD_HHMM.geojson
  WEA_Betrieb_NRW_clean_MMDD_HHMM.csv
  WEA_Betrieb_NRW_merge_MMDD_HHMM.log.txt
"""

import pandas as pd
import json
import math
from datetime import datetime

BASE = "/Users/jonathanstaiger/Library/Mobile Documents/com~apple~CloudDocs/Master SRP/Masterarbeit/Code/260315_Bereinigung_WEA_Daten/Export_WEA_MStr_und_NRW/"
OUT  = "/Users/jonathanstaiger/Library/Mobile Documents/com~apple~CloudDocs/Master SRP/Masterarbeit/Code/260315_Bereinigung_WEA_Daten/"

# ── Logger (stdout + Datei) ──────────────────────────────────────────────────

class Log:
    def __init__(self, path):
        self._f = open(path, "w", encoding="utf-8")
        self._lines = []

    def __call__(self, text=""):
        print(text)
        self._f.write(text + "\n")

    def section(self, title):
        self("")
        self(f"{'='*70}")
        self(f"  {title}")
        self(f"{'='*70}")

    def flush(self):
        self._f.close()

ts = datetime.now().strftime("%m%d_%H%M")
log = Log(OUT + f"WEA_Betrieb_NRW_merge_{ts}.log.txt")
log(f"WEA Betrieb NRW -- Merge-Protokoll")
log(f"Erstellt: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

# ── Hilfsfunktionen ──────────────────────────────────────────────────────────

def fix_decimal(series):
    return pd.to_numeric(
        series.astype(str).str.replace(",", ".", regex=False).str.strip(),
        errors="coerce"
    )

def coalesce(*series):
    result = series[0].copy()
    for s in series[1:]:
        result = result.where(result.notna(), s)
    return result

def haversine_m(lon1, lat1, lon2, lat2):
    """Abstand in Metern zwischen zwei WGS84-Punkten."""
    R = 6_371_000
    lo1, la1, lo2, la2 = map(math.radians, [lon1, lat1, lon2, lat2])
    dlo = lo2 - lo1
    dla = la2 - la1
    a = math.sin(dla/2)**2 + math.cos(la1)*math.cos(la2)*math.sin(dlo/2)**2
    return R * 2 * math.asin(min(1, math.sqrt(a)))

def to_geojson(df, lon_col, lat_col, path):
    def safe(v):
        if v is None:
            return None
        if isinstance(v, float) and math.isnan(v):
            return None
        if isinstance(v, (int, float)):
            return v
        return str(v)

    features = []
    prop_cols = [c for c in df.columns if c not in (lon_col, lat_col)]
    for _, row in df.iterrows():
        lon, lat = row[lon_col], row[lat_col]
        if pd.isna(lon) or pd.isna(lat):
            continue
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [float(lon), float(lat)]},
            "properties": {c: safe(row[c]) for c in prop_cols}
        })

    with open(path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f,
                  ensure_ascii=False)
    return len(features)

# ── Einlesen ─────────────────────────────────────────────────────────────────

log.section("Eingabedaten")
betrieb_m = pd.read_csv(BASE + "WEA_inBetrieb_MStr_Daten.csv", dtype=str)
betrieb_l = pd.read_csv(BASE + "WEA_inBetrieb_NRW_Daten.csv",  dtype=str)
log(f"  WEA_inBetrieb_MStr_Daten.csv : {len(betrieb_m):>5} Zeilen")
log(f"  WEA_inBetrieb_NRW_Daten.csv  : {len(betrieb_l):>5} Zeilen")

# ── Schluessel normalisieren ─────────────────────────────────────────────────

KEY = "MaStR-Nr. der Einheit"
betrieb_m[KEY]        = betrieb_m[KEY].str.strip()
betrieb_l["LANUV_ID"] = betrieb_l["LANUV_ID"].str.strip()

# LANUV Betrieb: Y=Breitengrad, X=Laengengrad
betrieb_l = betrieb_l.rename(columns={"X": "lon_lanuv", "Y": "lat_lanuv"})

# MStr Koordinatenspalten robust (Umlaut-sicher)
lon_col_m = next(c for c in betrieb_m.columns if "ngengrad" in c)
lat_col_m = next(c for c in betrieb_m.columns if "itengrad" in c)
betrieb_m = betrieb_m.rename(columns={lon_col_m: "lon_mstr", lat_col_m: "lat_mstr"})

# ── Numerische Felder normalisieren ──────────────────────────────────────────

for col in ["lon_lanuv", "lat_lanuv", "UTM32_O", "UTM32_N",
            "Durchmes", "Nab_Hoeh", "Ges_Hoeh", "Leist_kW"]:
    betrieb_l[col] = fix_decimal(betrieb_l[col])

for col in ["lon_mstr", "lat_mstr",
            "Rotordurchmesser der Windenergieanlage",
            "Bruttoleistung der Einheit",
            "Installierte Leistung der EEG-Anlage"]:
    if col in betrieb_m.columns:
        betrieb_m[col] = fix_decimal(betrieb_m[col])

# Nabenhoehe MStr (Umlaut-sicher)
nab_col_m = next((c for c in betrieb_m.columns if "abenh" in c), None)
if nab_col_m:
    betrieb_m[nab_col_m] = fix_decimal(betrieb_m[nab_col_m])

# ── Schluesselanalyse ────────────────────────────────────────────────────────

log.section("Schluesselanalyse LANUV")
bl_see = betrieb_l[betrieb_l["LANUV_ID"].str.startswith("SEE")].copy()
bl_wea = betrieb_l[betrieb_l["LANUV_ID"].str.startswith("WEA_")].copy()
bl_other = betrieb_l[~betrieb_l["LANUV_ID"].str.startswith(("SEE", "WEA_"))].copy()
log(f"  Gesamt                             : {len(betrieb_l):>5}")
log(f"  SEE-IDs  (joinbar mit MStr)        : {len(bl_see):>5}")
log(f"  WEA_-IDs (kein MStr-Match moegl.)  : {len(bl_wea):>5}")
if len(bl_other):
    log(f"  WARNUNG: sonstige IDs              : {len(bl_other):>5}")
    for lid in bl_other["LANUV_ID"]:
        log(f"    {lid}")

# ── Ueberschneidungsanalyse ──────────────────────────────────────────────────

log.section("Ueberschneidungsanalyse MStr / LANUV")
m_keys  = set(betrieb_m[KEY])
l_keys  = set(bl_see["LANUV_ID"])
both    = m_keys & l_keys
only_m  = m_keys - l_keys
only_l  = l_keys - m_keys
log(f"  In beiden Quellen         : {len(both):>5}")
log(f"  Nur in MStr               : {len(only_m):>5}")
log(f"  Nur in LANUV (SEE-IDs)    : {len(only_l):>5}")
log(f"  Nur in LANUV (WEA_-IDs)   : {len(bl_wea):>5}")
log(f"  Summe eindeutige Anlagen  : {len(both)+len(only_m)+len(only_l)+len(bl_wea):>5}")

# ── Duplikatpruefung ─────────────────────────────────────────────────────────

log.section("Duplikatpruefung Schluessel")
dup_m = betrieb_m[betrieb_m.duplicated(KEY, keep=False)][KEY].unique()
dup_l = bl_see[bl_see.duplicated("LANUV_ID", keep=False)]["LANUV_ID"].unique()
if len(dup_m) == 0:
    log("  MStr:  keine doppelten Schluessel")
else:
    log(f"  WARNUNG MStr: {len(dup_m)} doppelte Schluessel:")
    for k in dup_m:
        log(f"    {k}")
if len(dup_l) == 0:
    log("  LANUV: keine doppelten Schluessel")
else:
    log(f"  WARNUNG LANUV: {len(dup_l)} doppelte Schluessel:")
    for k in dup_l:
        log(f"    {k}")

# ── Outer Join ───────────────────────────────────────────────────────────────

log.section("Join")
merged = betrieb_m.merge(
    bl_see.rename(columns={"LANUV_ID": KEY}),
    on=KEY,
    how="outer",
    suffixes=("_mstr", "_lanuv")
)
log(f"  MStr Zeilen             : {len(betrieb_m):>5}")
log(f"  LANUV SEE Zeilen        : {len(bl_see):>5}")
log(f"  Outer-Join Ergebnis     : {len(merged):>5}")
expected = len(both) + len(only_m) + len(only_l)
if len(merged) != expected:
    log(f"  WARNUNG: Erwartet {expected}, erhalten {len(merged)} -- Duplikate pruefen")

# ── Koordinatenkonflikte ─────────────────────────────────────────────────────

log.section("Koordinatenkonflikte (beide Quellen vorhanden)")
coord_both = merged.dropna(subset=["lon_lanuv", "lat_lanuv", "lon_mstr", "lat_mstr"])
log(f"  Anlagen mit Koordinaten in beiden Quellen: {len(coord_both)}")

if len(coord_both) > 0:
    abstaende = coord_both.apply(
        lambda r: haversine_m(r["lon_lanuv"], r["lat_lanuv"],
                              r["lon_mstr"],  r["lat_mstr"]), axis=1
    )
    for schwelle in [10, 50, 100, 500]:
        n = (abstaende > schwelle).sum()
        log(f"  Abstand > {schwelle:>4} m  : {n:>4} Anlagen")

    detail = coord_both[abstaende > 500].copy()
    detail["_abstand_m"] = abstaende[abstaende > 500]
    if len(detail):
        log(f"\n  Details Abstand > 500 m (LANUV-Koordinate wird verwendet):")
        log(f"  {'MaStR-ID':<22} {'Abst_m':>8}  {'LANUV lon':>11} {'LANUV lat':>10}  {'MStr lon':>11} {'MStr lat':>10}")
        log(f"  {'-'*22} {'-'*8}  {'-'*11} {'-'*10}  {'-'*11} {'-'*10}")
        for _, r in detail.iterrows():
            log(f"  {r.get(KEY,'?'):<22} {r['_abstand_m']:>8.0f}  "
                f"{r['lon_lanuv']:>11.6f} {r['lat_lanuv']:>10.6f}  "
                f"{r['lon_mstr']:>11.6f} {r['lat_mstr']:>10.6f}")

# ── Wertkonflikte technische Felder ──────────────────────────────────────────

log.section("Wertkonflikte technische Felder (beide Quellen vorhanden)")

rotor_col_m = "Rotordurchmesser der Windenergieanlage"
nab_col_m_final = nab_col_m  # bereits ermittelt oben

for label, col_l, col_m, warn, detail_thresh in [
    ("Rotordurchmesser", "Durchmes",  rotor_col_m,   2.0,  5.0),
    ("Nabenhoehe",       "Nab_Hoeh",  nab_col_m_final, 2.0, 5.0),
]:
    if col_m is None or col_m not in merged.columns:
        log(f"\n  {label}: MStr-Spalte nicht gefunden, uebersprungen")
        continue
    rows = merged.dropna(subset=[col_l, col_m]).copy()
    rows["_diff"] = (rows[col_l].astype(float) - rows[col_m].astype(float)).abs()
    log(f"\n  {label}  (beide Quellen vorhanden: {len(rows)})")
    log(f"    Abweichung >  {warn} m : {(rows['_diff'] > warn).sum():>4} Anlagen")
    log(f"    Abweichung > {detail_thresh} m : {(rows['_diff'] > detail_thresh).sum():>4} Anlagen")
    detail_rows = rows[rows["_diff"] > detail_thresh]
    if len(detail_rows):
        log(f"    Details (Abweichung > {detail_thresh} m, LANUV-Wert wird verwendet):")
        log(f"    {'MaStR-ID':<22} {'LANUV':>8} {'MStr':>8} {'Diff':>8}")
        log(f"    {'-'*22} {'-'*8} {'-'*8} {'-'*8}")
        for _, r in detail_rows.iterrows():
            log(f"    {r.get(KEY,'?'):<22} {float(r[col_l]):>8.1f} {float(r[col_m]):>8.1f} {r['_diff']:>8.1f}")

# ── Felder zusammenfuehren ───────────────────────────────────────────────────

merged["lon"] = coalesce(merged["lon_lanuv"], merged["lon_mstr"])
merged["lat"] = coalesce(merged["lat_lanuv"], merged["lat_mstr"])

merged["Rotordurchmesser_m"] = coalesce(
    merged["Durchmes"],
    merged[rotor_col_m]
)
merged["Nabenhoehe_m"] = coalesce(
    merged["Nab_Hoeh"],
    merged[nab_col_m_final] if nab_col_m_final and nab_col_m_final in merged.columns
        else pd.Series([float("nan")] * len(merged), index=merged.index)
)
merged["Leistung_kW"] = coalesce(
    merged["Leist_kW"],
    merged["Bruttoleistung der Einheit"]
)

# Gemeinde: in beiden Quellen vorhanden -> nach Join suffixed
merged["Gemeinde"] = (merged["Gemeinde_lanuv"].combine_first(merged["Gemeinde_mstr"])
    if "Gemeinde_lanuv" in merged.columns and "Gemeinde_mstr" in merged.columns
    else merged.get("Gemeinde_lanuv", merged.get("Gemeinde_mstr", pd.Series(dtype=str))))

herstell_l = "Herstell_lanuv" if "Herstell_lanuv" in merged.columns else "Herstell"
anl_typ_l  = "Anl_Typ_lanuv"  if "Anl_Typ_lanuv"  in merged.columns else "Anl_Typ"
merged["Hersteller"] = coalesce(merged[herstell_l], merged["Hersteller der Windenergieanlage"])
merged["Anlagentyp"] = coalesce(merged[anl_typ_l],  merged["Typenbezeichnung"])

# ── Ausgabespalten definieren ────────────────────────────────────────────────

verwaltung = [
    KEY,
    "Anzeige-Name der Einheit",
    "Betriebs-Status",
    "Inbetriebnahmedatum der Einheit",
    "Name des Anlagenbetreibers (nur Org.)",
    "MaStR-Nr. des Anlagenbetreibers",
    "Name des Anschluss-Netzbetreibers",
    "MaStR-Nr. des Anschluss-Netzbetreibers",
    "Netzbetreiberprüfung",
    "Spannungsebene",
    "MaStR-Nr. der EEG-Anlage",
    "EEG-Anlagenschlüssel",
    "Inbetriebnahmedatum der EEG-Anlage",
    "Installierte Leistung der EEG-Anlage",
    "Zuschlagnummer (EEG/KWK-Ausschreibung)",
    "MaStR-Nr. der Genehmigung",
    "Name des Windparks",
    "Planungsregion",
    "Postleitzahl", "Ort", "Gemeinde", "Landkreis", "Bundesland",
]
lanuv_felder = [
    "UTM32_O", "UTM32_N",
    "Reg_Bezirk", "Plan_Reg", "GKZ",
    "Status", "Inb_Dat", "Inb_Jahr", "Ges_Hoeh",
]
tech_felder = [
    "Rotordurchmesser_m", "Nabenhoehe_m", "Leistung_kW",
    "Hersteller", "Anlagentyp",
]

keep = verwaltung + lanuv_felder + tech_felder + ["lon", "lat"]
keep = [c for c in keep if c in merged.columns]
out  = merged[keep].copy()

# ── WEA_-IDs anhaengen ──────────────────────────────────────────────────────

wea_out = bl_wea.rename(columns={
    "LANUV_ID":  KEY,
    "Durchmes":  "Rotordurchmesser_m",
    "Nab_Hoeh":  "Nabenhoehe_m",
    "Leist_kW":  "Leistung_kW",
    "Herstell":  "Hersteller",
    "Anl_Typ":   "Anlagentyp",
    "lon_lanuv": "lon",
    "lat_lanuv": "lat",
})
out = pd.concat([out, wea_out[[c for c in keep if c in wea_out.columns]]],
                ignore_index=True)

# ── Koordinatenlose Zeilen verwerfen ─────────────────────────────────────────

log.section("Fehlende Koordinaten")
no_coord = out[out["lon"].isna() | out["lat"].isna()]
if len(no_coord):
    log(f"  WARNUNG: {len(no_coord)} Anlagen ohne Koordinaten -- werden verworfen:")
    for _, r in no_coord.iterrows():
        log(f"    {r.get(KEY, '?')}")
else:
    log("  Keine Anlagen ohne Koordinaten.")
before = len(out)
out = out.dropna(subset=["lon", "lat"])
log(f"  Verworfen: {before - len(out)},  verbleibend: {len(out)}")

# ── Herkunft Koordinaten ─────────────────────────────────────────────────────

log.section("Herkunft der finalen Koordinaten")
has_utm = out["UTM32_O"].notna().sum() if "UTM32_O" in out.columns else 0
log(f"  Mit UTM32-Koordinaten (aus LANUV)  : {has_utm:>5}")
log(f"  Nur WGS84 / nur MStr-Quelle        : {len(out) - has_utm:>5}")

# ── Vollstaendigkeit Ausgabe ─────────────────────────────────────────────────

log.section("Vollstaendigkeit Ausgabe")
check_felder = {
    "Rotordurchmesser_m":                "Rotordurchmesser",
    "Nabenhoehe_m":                      "Nabenhoehe",
    "Leistung_kW":                       "Leistung",
    "Hersteller":                        "Hersteller",
    "Inbetriebnahmedatum der Einheit":   "Inbetriebnahme",
    "Name des Anlagenbetreibers (nur Org.)": "Betreiber",
    "Gemeinde":                          "Gemeinde",
}
log(f"  {'Feld':<30} {'Vorhanden':>10} {'Fehlend':>10} {'Quote':>8}")
log(f"  {'-'*30} {'-'*10} {'-'*10} {'-'*8}")
for col, label in check_felder.items():
    if col not in out.columns:
        log(f"  {label:<30} {'---':>10} {'---':>10} {'---':>8}  (Spalte fehlt)")
        continue
    valid   = out[col].notna().sum()
    missing = len(out) - valid
    pct     = 100 * valid / len(out)
    flag    = "  !" if pct < 90 else ""
    log(f"  {label:<30} {valid:>10} {missing:>10} {pct:>7.1f}%{flag}")

# ── Ausgabe schreiben ────────────────────────────────────────────────────────

log.section("Ausgabe")
geojson_path = OUT + f"WEA_Betrieb_NRW_clean_{ts}.geojson"
csv_path     = OUT + f"WEA_Betrieb_NRW_clean_{ts}.csv"
n_geo = to_geojson(out, "lon", "lat", geojson_path)
out.to_csv(csv_path, index=False, encoding="utf-8-sig")
log(f"  WEA_Betrieb_NRW_clean_{ts}.geojson    : {n_geo} Features")
log(f"  WEA_Betrieb_NRW_clean_{ts}.csv        : {len(out)} Zeilen")
log(f"  WEA_Betrieb_NRW_merge_{ts}.log.txt    : {OUT}WEA_Betrieb_NRW_merge_{ts}.log.txt")
log("")
log("Fertig.")
log.flush()