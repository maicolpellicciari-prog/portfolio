#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
research_data.py — raccolta e screening settimanale per la scheda "Ricerca".

1) legge il mandato da settings.research_mandate (se manca, scrive quello di base);
2) costruisce l'universo: S&P 500 (Wikipedia) + grandi societa' europee (elenco in questo file);
   toglie i settori e i titoli esclusi dal mandato (di base tecnologia, comunicazione e i titoli piu' legati al tema AI);
3) passata veloce su tutti (yfinance .info): punteggio composito per fattori, confrontato con il proprio settore:
   valore, qualita', crescita, prezzo, consenso degli analisti, rischio;
4) passata approfondita sui migliori N (+ la watchlist del mandato): bilanci 4-5 anni, P/E storico, rendimenti,
   stime, target, upgrade/downgrade, notizie, calendario, confronto con i concorrenti;
5) salva tutto in settings.research_data. La routine settimanale di Claude lo legge e scrive i report.

Nessuna raccomandazione: sono dati e un punteggio per ordinare, non un giudizio di acquisto.
Richiede SUPABASE_URL e SUPABASE_SERVICE_KEY (in locale: file .env).
Uso:  python research_data.py [--dry] [--limit N] [--tickers A,B,...]
"""
import os, sys, re, json, math, time, datetime, argparse, warnings, statistics
import requests
import yfinance as yf

warnings.filterwarnings("ignore")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

MANDATO_BASE = {
    "descrizione": "Opportunita' di valutazione in settori non legati all'AI, USA ed Europa",
    "settori_esclusi": ["Technology", "Communication Services"],
    # titoli di altri settori molto legati al tema AI (elettrificazione dei data center ecc.): fuori dallo screening
    "ticker_esclusi": ["GEV", "VRT", "ETN", "CEG", "VST", "NRG", "PWR", "SU.PA", "PRY.MI", "ABBN.SW", "LR.PA", "SIE.DE", "FIX"],
    "watchlist": [],          # ticker da analizzare sempre in dettaglio (es. su richiesta)
    "n_candidati": 6,         # quanti titoli passano alla scheda di dettaglio
    "min_cap_mld": 5,         # capitalizzazione minima, miliardi nella valuta di quotazione
    "pesi": {"valore": 0.30, "qualita": 0.25, "crescita": 0.15, "prezzo": 0.10, "consenso": 0.10, "rischio": 0.10},
}

GICS_A_YAHOO = {"Information Technology": "Technology", "Health Care": "Healthcare", "Financials": "Financial Services",
                "Consumer Discretionary": "Consumer Cyclical", "Consumer Staples": "Consumer Defensive",
                "Materials": "Basic Materials"}

EUROPA = """SAP.DE SIE.DE ALV.DE MUV2.DE DTE.DE BAS.DE BAYN.DE BMW.DE MBG.DE VOW3.DE DBK.DE DB1.DE ADS.DE IFX.DE RWE.DE
EOAN.DE HEN3.DE FRE.DE FME.DE MRK.DE DHL.DE HEI.DE CON.DE SY1.DE BEI.DE SHL.DE ENR.DE AIR.PA MC.PA OR.PA RMS.PA TTE.PA
SAN.PA AI.PA SU.PA BNP.PA CS.PA DG.PA EL.PA KER.PA SAF.PA RI.PA ORA.PA VIE.PA ENGI.PA GLE.PA ACA.PA BN.PA LR.PA PUB.PA
VIV.PA HO.PA SGO.PA ML.PA MT.AS ENI.MI ENEL.MI ISP.MI UCG.MI G.MI RACE.MI STLAM.MI PRY.MI TRN.MI SRG.MI MONC.MI MB.MI
BAMI.MI BPE.MI BGN.MI AMP.MI CPR.MI DIA.MI REC.MI PST.MI LDO.MI SPM.MI IP.MI INW.MI HER.MI A2A.MI UNI.MI ASML.AS
HEIA.AS INGA.AS AD.AS PHIA.AS WKL.AS AKZA.AS NN.AS ABN.AS DSFIR.AS UMG.AS RAND.AS PRX.AS ASM.AS IMCD.AS SAN.MC BBVA.MC
IBE.MC ITX.MC TEF.MC REP.MC CABK.MC FER.MC ELE.MC AENA.MC ABI.BR UCB.BR KBC.BR SOLB.BR NESN.SW ROG.SW NOVN.SW UBSG.SW
ZURN.SW ABBN.SW CFR.SW LONN.SW SIKA.SW GIVN.SW ALC.SW HOLN.SW SREN.SW SCMN.SW GEBN.SW SLHN.SW KNIN.SW SHEL.L AZN.L
HSBA.L ULVR.L BP.L GSK.L DGE.L RIO.L BATS.L LSEG.L REL.L BARC.L LLOY.L NWG.L VOD.L TSCO.L NG.L SSE.L IMB.L GLEN.L AAL.L
BA.L RR.L CPG.L EXPN.L RKT.L PRU.L AV.L LGEN.L WPP.L NOVO-B.CO ORSTED.CO MAERSK-B.CO DSV.CO VWS.CO CARL-B.CO VOLV-B.ST
ATCO-A.ST SEB-A.ST HM-B.ST INVE-B.ST EQNR.OL NHY.OL DNB.OL TEL.OL NESTE.HE SAMPO.HE FORTUM.HE KNEBV.HE UPM.HE""".split()

# Riserva se Wikipedia non risponde: grandi societa' USA non tecnologiche
USA_RISERVA = """JNJ PG KO PEP WMT COST HD LOW MCD SBUX NKE TGT CVS UNH LLY ABBV MRK PFE AMGN BMY GILD MDT ABT TMO DHR ISRG SYK BDX
JPM BAC WFC C GS MS BLK SCHW AXP V MA BRK-B PGR CB MMC AIG MET PRU XOM CVX COP EOG SLB OXY MPC PSX VLO KMI WMB OKE
CAT DE HON UNP UPS FDX LMT RTX GD NOC BA MMM EMR ITW CSX NSC LIN SHW APD ECL FCX NEM DD DOW NEE DUK SO D AEP EXC SRE
PLD AMT EQIX CCI PSA O SPG WELL MO PM MDLZ CL KMB GIS KHC GM F TJX ORLY ROST MAR HLT""".split()


def load_env():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def num(x):
    try:
        if x is None:
            return None
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except Exception:
        return None


def clean(o, nd=4):
    """Rende serializzabile: NaN -> None, numeri arrotondati, Timestamp -> stringa."""
    if o is None:
        return None
    if isinstance(o, dict):
        return {str(k): clean(v, nd) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v, nd) for v in o]
    if hasattr(o, "isoformat"):
        return str(o)[:10]
    if hasattr(o, "item"):
        o = o.item()
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else round(o, nd)
    return o


# ------------------------------------------------------------------ universo
def universo_usa():
    try:
        r = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=30)
        r.raise_for_status()
        from bs4 import BeautifulSoup
        t = BeautifulSoup(r.text, "html.parser").find("table", id="constituents")
        out = []
        for tr in t.find_all("tr")[1:]:
            td = [c.get_text(strip=True) for c in tr.find_all("td")]
            if len(td) >= 3:
                out.append((td[0].replace(".", "-"), GICS_A_YAHOO.get(td[2], td[2])))
        if len(out) > 400:
            return out, "Wikipedia S&P 500"
    except Exception as e:
        print("  Wikipedia non raggiungibile:", repr(e)[:100])
    return [(t, None) for t in USA_RISERVA], "elenco di riserva"


# ------------------------------------------------------------------ passata veloce
CAMPI = ["shortName", "longName", "sector", "industry", "country", "currency", "financialCurrency", "marketCap",
         "trailingPE", "forwardPE", "priceToBook", "enterpriseToEbitda", "enterpriseValue", "freeCashflow",
         "operatingCashflow", "totalDebt", "totalCash", "debtToEquity", "currentRatio", "returnOnEquity",
         "returnOnAssets", "operatingMargins", "profitMargins", "grossMargins", "revenueGrowth", "earningsGrowth",
         "dividendYield", "payoutRatio", "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "currentPrice", "targetMeanPrice",
         "targetLowPrice", "targetHighPrice", "recommendationMean", "numberOfAnalystOpinions", "beta",
         "trailingEps", "forwardEps", "fiftyDayAverage", "twoHundredDayAverage", "netIncomeToCommon", "totalRevenue",
         "ebitda", "shortRatio", "heldPercentInstitutions"]
FINANZIARI = {"Financial Services", "Real Estate"}


def info_veloce(tk):
    for tent in range(3):
        try:
            i = yf.Ticker(tk).info
            if not i or not (i.get("marketCap") or i.get("currentPrice")):
                return None
            return {k: i.get(k) for k in CAMPI}
        except Exception as e:
            if "429" in str(e) or "Too Many" in str(e):
                time.sleep(8 * (tent + 1))
            else:
                time.sleep(1.5)
    return None


def metriche(d):
    """Grandezze derivate usate nel punteggio (None se non calcolabili)."""
    m = {}
    cap, px = num(d.get("marketCap")), num(d.get("currentPrice"))
    stessa_valuta = (d.get("currency") or "").upper() == (d.get("financialCurrency") or "").upper()
    fin = d.get("sector") in FINANZIARI
    m["fwdPE"] = num(d.get("forwardPE")) if (num(d.get("forwardPE")) or 0) > 0 else None
    m["PB"] = num(d.get("priceToBook")) if (num(d.get("priceToBook")) or 0) > 0 else None   # negativo = patrimonio netto negativo
    m["EV_EBITDA"] = None if fin else (num(d.get("enterpriseToEbitda")) if (num(d.get("enterpriseToEbitda")) or 0) > 0 else None)
    fcf = num(d.get("freeCashflow"))
    m["FCF_yield"] = None if (fin or not cap or fcf is None or not stessa_valuta) else fcf / cap
    dy = num(d.get("dividendYield"))   # yfinance 1.x: in percentuale (1.94 = 1,94%)
    m["div_yield"] = None if dy is None else dy / 100.0
    m["ROE"] = num(d.get("returnOnEquity"))
    m["margine_op"] = num(d.get("operatingMargins"))
    m["debt_equity"] = None if fin else num(d.get("debtToEquity"))
    ni, ocf = num(d.get("netIncomeToCommon")), num(d.get("operatingCashflow"))
    m["cassa_su_utile"] = None if (fin or not ni or ni <= 0 or ocf is None) else ocf / ni
    m["crescita_ricavi"] = num(d.get("revenueGrowth"))
    eg = num(d.get("earningsGrowth"))
    m["crescita_utili"] = None if eg is None else max(-1.0, min(eg, 1.5))
    te, fe = num(d.get("trailingEps")), num(d.get("forwardEps"))
    m["crescita_eps_att"] = None if (te is None or fe is None or te <= 0) else max(-1.0, min(fe / te - 1, 1.5))
    hi = num(d.get("fiftyTwoWeekHigh"))
    m["sconto_massimi"] = None if (not hi or not px) else 1 - px / hi
    dma = num(d.get("twoHundredDayAverage"))
    m["vs_200d"] = None if (not dma or not px) else px / dma - 1
    tp = num(d.get("targetMeanPrice"))
    m["upside_target"] = None if (not tp or not px) else tp / px - 1
    rm = num(d.get("recommendationMean"))
    m["consenso"] = rm if (rm is not None and (num(d.get("numberOfAnalystOpinions")) or 0) >= 5) else None
    m["beta"] = num(d.get("beta"))
    po = num(d.get("payoutRatio"))
    m["payout"] = po
    return m


# fattore -> (metrica, direzione: +1 piu' alto e' meglio, -1 piu' basso e' meglio)
FATTORI = {
    "valore": [("fwdPE", -1), ("EV_EBITDA", -1), ("PB", -1), ("FCF_yield", +1), ("div_yield", +1)],
    "qualita": [("ROE", +1), ("margine_op", +1), ("debt_equity", -1), ("cassa_su_utile", +1)],
    "crescita": [("crescita_ricavi", +1), ("crescita_utili", +1), ("crescita_eps_att", +1)],
    "prezzo": [("sconto_massimi", +1), ("vs_200d", -1)],
    "consenso": [("upside_target", +1), ("consenso", -1)],
    "rischio": [("beta", -1), ("payout", -1)],
}


def percentile(valori, v):
    n = len(valori)
    if n == 0:
        return None
    minori = sum(1 for x in valori if x < v)
    uguali = sum(1 for x in valori if x == v)
    return (minori + 0.5 * uguali) / n


def punteggi(righe, pesi):
    """Percentile di ogni metrica dentro il proprio settore (se ha >= 8 titoli, altrimenti su tutto l'universo)."""
    per_settore = {}
    for r in righe:
        per_settore.setdefault(r["sector"], []).append(r)
    for r in righe:
        gruppo = per_settore[r["sector"]] if len(per_settore[r["sector"]]) >= 8 else righe
        fatt = {}
        for nome, mets in FATTORI.items():
            ps = []
            for met, verso in mets:
                v = r["m"].get(met)
                if v is None:
                    continue
                vals = [g["m"][met] for g in gruppo if g["m"].get(met) is not None]
                if len(vals) < 5:
                    continue
                p = percentile(vals, v)
                ps.append(p if verso > 0 else 1 - p)
            fatt[nome] = round(sum(ps) / len(ps) * 100, 1) if ps else None
        usati = {k: w for k, w in pesi.items() if fatt.get(k) is not None}
        tot = sum(usati.values())
        r["fattori"] = fatt
        r["score"] = round(sum(fatt[k] * w for k, w in usati.items()) / tot, 1) if tot >= 0.5 else None
        r["avvisi"] = avvisi(r)


def avvisi(r):
    d, m, a = r["d"], r["m"], []
    if (m.get("payout") or 0) > 1.0:
        a.append("dividendo superiore all'utile (payout > 100%)")
    if m.get("debt_equity") is not None and m["debt_equity"] > 200:
        a.append("debito alto rispetto al patrimonio (D/E > 200%)")
    fcf = num(d.get("freeCashflow"))
    if fcf is not None and fcf < 0 and d.get("sector") not in FINANZIARI:
        a.append("flusso di cassa libero negativo")
    if (m.get("sconto_massimi") or 0) > 0.35:
        a.append("prezzo oltre il 35% sotto il massimo a 52 settimane: capire perche' (rischio di 'coltello che cade')")
    if (num(d.get("trailingPE")) or 1) < 0:
        a.append("utile netto negativo")
    if (num(d.get("numberOfAnalystOpinions")) or 0) < 5:
        a.append("pochi analisti che lo seguono (consenso poco affidabile)")
    if (d.get("currency") or "") == "GBp":
        a.append("quotato in pence: attenzione alle unita' di misura")
    if (d.get("currency") or "").upper() != (d.get("financialCurrency") or "").upper():
        a.append("valuta di quotazione diversa da quella dei bilanci: alcuni rapporti non sono calcolati")
    return a


# ------------------------------------------------------------------ passata approfondita
RIGHE_CONTO = {
    "income": ["Total Revenue", "Gross Profit", "Operating Income", "EBITDA", "Net Income", "Diluted EPS", "Interest Expense"],
    "balance": ["Total Debt", "Net Debt", "Cash And Cash Equivalents", "Stockholders Equity", "Total Assets"],
    "cash": ["Operating Cash Flow", "Capital Expenditure", "Free Cash Flow", "Repurchase Of Capital Stock",
             "Cash Dividends Paid", "Common Stock Dividend Paid"],
}


def tabella(df, righe, n=5):
    out = {}
    if df is None or getattr(df, "empty", True):
        return out
    cols = list(df.columns)[:n]
    for r in righe:
        if r in df.index:
            out[r] = {str(c)[:10]: clean(num(df.loc[r, c]), 3) for c in cols}
    return out


def rend(serie, giorni):
    if len(serie) <= giorni:
        return None
    return round(float(serie.iloc[-1] / serie.iloc[-1 - giorni] - 1), 4)


def dettaglio(tk, base):
    t = yf.Ticker(tk)
    dd = {}
    try:
        dd["conto_economico_annuale"] = tabella(t.income_stmt, RIGHE_CONTO["income"])
        dd["stato_patrimoniale_annuale"] = tabella(t.balance_sheet, RIGHE_CONTO["balance"])
        dd["flussi_di_cassa_annuali"] = tabella(t.cashflow, RIGHE_CONTO["cash"])
        dd["conto_economico_trimestrale"] = tabella(t.quarterly_income_stmt, ["Total Revenue", "Operating Income", "Net Income", "Diluted EPS"], 5)
    except Exception as e:
        dd["errore_bilanci"] = repr(e)[:100]
    try:  # prezzi: rendimenti, volatilita', posizione nel range a 5 anni, P/E storico
        h = t.history(period="6y", interval="1d", auto_adjust=False)["Close"].dropna()
        if len(h) > 260:
            ultimo = h.iloc[-1]
            r5 = h[h.index >= h.index[-1] - datetime.timedelta(days=5 * 365)]
            dd["prezzi"] = {
                "ultimo": clean(ultimo, 2), "rend_1m": rend(h, 21), "rend_3m": rend(h, 63), "rend_6m": rend(h, 126),
                "rend_12m": rend(h, 252), "rend_3a": rend(h, 756) if len(h) > 757 else None,
                "volatilita_annua": round(float(h.pct_change().dropna().iloc[-252:].std() * math.sqrt(252)), 4),
                "max_5a": clean(r5.max(), 2), "min_5a": clean(r5.min(), 2),
                "posizione_range_5a": round(float((ultimo - r5.min()) / (r5.max() - r5.min())), 3) if r5.max() > r5.min() else None,
                "media_200g": clean(h.iloc[-200:].mean(), 2),
                "calo_dal_max_5a": round(float(ultimo / r5.max() - 1), 4),
            }
            eps = (dd.get("conto_economico_annuale") or {}).get("Diluted EPS") or {}
            pe = []
            for data, e in eps.items():
                if e and e > 0:
                    px = h[h.index <= data]
                    if len(px):
                        pe.append({"anno_fiscale": data[:4], "pe": round(float(px.iloc[-1]) / e, 1)})
            dd["pe_storico_a_fine_esercizio"] = pe
            if pe:
                dd["pe_storico_mediana"] = round(statistics.median(x["pe"] for x in pe), 1)
    except Exception as e:
        dd["errore_prezzi"] = repr(e)[:100]
    try:
        dv = t.dividends
        if dv is not None and len(dv):
            per_anno = dv.groupby(dv.index.year).sum()
            dd["dividendi_per_anno"] = {str(int(a)): round(float(v), 3) for a, v in per_anno.iloc[-6:].items()}
    except Exception:
        pass
    for chiave, attr in [("stime_utile", "earnings_estimate"), ("stime_ricavi", "revenue_estimate"),
                         ("stime_crescita", "growth_estimates"), ("revisioni_eps_30g_90g", "eps_trend")]:
        try:
            df = getattr(t, attr)
            if df is not None and not df.empty:
                dd[chiave] = clean(df.reset_index().to_dict(orient="records"), 3)
        except Exception:
            pass
    try:
        dd["target_analisti"] = clean(t.analyst_price_targets, 2)
    except Exception:
        pass
    try:
        ud = t.upgrades_downgrades
        if ud is not None and not ud.empty:
            dd["upgrade_downgrade_recenti"] = clean(ud.head(8).reset_index().to_dict(orient="records"), 2)
    except Exception:
        pass
    try:
        rs = t.recommendations_summary
        if rs is not None and not rs.empty:
            dd["raccomandazioni_analisti_conteggio"] = clean(rs.head(3).to_dict(orient="records"), 0)
    except Exception:
        pass
    try:
        cal = t.calendar
        if cal:
            dd["calendario"] = clean(cal, 3)
    except Exception:
        pass
    try:
        nw = []
        for n in (t.news or [])[:8]:
            c = n.get("content", n)
            url = ((c.get("canonicalUrl") or {}).get("url")) or c.get("link") or ""
            if not url.startswith("https://"):
                url = ""
            nw.append({"titolo": c.get("title"), "fonte": (c.get("provider") or {}).get("displayName") or c.get("publisher"),
                       "data": str(c.get("pubDate") or c.get("displayTime") or "")[:10], "url": url})
        dd["notizie"] = nw
    except Exception:
        pass
    try:
        dd["descrizione_attivita"] = (t.info.get("longBusinessSummary") or "")[:900]
        dd["dipendenti"] = t.info.get("fullTimeEmployees")
        dd["sito"] = t.info.get("website")
    except Exception:
        pass
    return dd


# ------------------------------------------------------------------ principale
def mediane_settore(righe):
    out = {}
    per = {}
    for r in righe:
        per.setdefault(r["sector"], []).append(r)
    for s, g in per.items():
        med = {}
        for met in ["fwdPE", "EV_EBITDA", "PB", "FCF_yield", "div_yield", "ROE", "margine_op", "crescita_ricavi", "sconto_massimi"]:
            vals = [x["m"][met] for x in g if x["m"].get(met) is not None]
            med[met] = round(statistics.median(vals), 4) if len(vals) >= 3 else None
        med["n"] = len(g)
        out[s] = med
    return out


def concorrenti(r, righe, n=5):
    ind = [x for x in righe if x["industry"] == r["industry"] and x["ticker"] != r["ticker"]]
    ind.sort(key=lambda x: -(num(x["d"].get("marketCap")) or 0))
    return [{"ticker": x["ticker"], "nome": x["nome"], "fwdPE": x["m"].get("fwdPE"), "EV_EBITDA": x["m"].get("EV_EBITDA"),
             "margine_op": x["m"].get("margine_op"), "crescita_ricavi": x["m"].get("crescita_ricavi"),
             "ROE": x["m"].get("ROE"), "div_yield": x["m"].get("div_yield")} for x in ind[:n]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="non scrive nel database")
    ap.add_argument("--limit", type=int, default=0, help="usa solo i primi N titoli dell'universo (prova)")
    ap.add_argument("--tickers", default="", help="analizza in dettaglio anche questi ticker (separati da virgola)")
    args = ap.parse_args()
    load_env()
    sb = None
    if not args.dry or not args.limit:
        try:
            from supabase import create_client
            sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
        except Exception as e:
            if not args.dry:
                sys.exit("Database non raggiungibile: " + repr(e)[:120])
    mandato = dict(MANDATO_BASE)
    if sb:
        r = sb.table("settings").select("value").eq("key", "research_mandate").execute().data
        if r:
            mandato.update(json.loads(r[0]["value"]))
        elif not args.dry:
            sb.table("settings").upsert([{"key": "research_mandate", "value": json.dumps(MANDATO_BASE, ensure_ascii=False)}], on_conflict="key").execute()
            print("Mandato di base scritto in settings.research_mandate")
    pesi = mandato.get("pesi") or MANDATO_BASE["pesi"]
    esclusi_set = set(mandato["settori_esclusi"])
    esclusi_tk = set(mandato["ticker_esclusi"])

    usa, fonte_usa = universo_usa()
    univ = [(t, s) for t, s in usa if s not in esclusi_set] + [(t, None) for t in EUROPA]
    univ = [(t, s) for t, s in univ if t not in esclusi_tk]
    watch = [t.strip() for t in (mandato.get("watchlist") or []) + [x for x in args.tickers.split(",") if x.strip()]]
    if args.limit:
        univ = univ[: args.limit // 2] + [(t, None) for t in EUROPA[: args.limit // 2]]
    print(f"Universo: {len(univ)} titoli ({fonte_usa} senza settori esclusi + Europa)")

    righe, errori = [], []
    for i, (tk, _) in enumerate(univ):
        d = info_veloce(tk)
        time.sleep(0.25)
        if not d:
            errori.append(tk)
            continue
        if d.get("sector") in esclusi_set:
            continue
        cap = num(d.get("marketCap"))
        if not cap or cap < mandato["min_cap_mld"] * 1e9 or not d.get("sector"):
            continue
        righe.append({"ticker": tk, "nome": d.get("longName") or d.get("shortName") or tk, "sector": d["sector"],
                      "industry": d.get("industry"), "country": d.get("country"), "d": d, "m": metriche(d)})
        if (i + 1) % 40 == 0:
            print(f"  {i+1}/{len(univ)} letti, {len(righe)} validi")
    print(f"Validi: {len(righe)}; senza dati: {len(errori)}")
    if len(righe) < 20 and not args.limit:
        sys.exit("Troppo pochi titoli letti: Yahoo ha probabilmente limitato le richieste. Riprovo la prossima volta.")

    punteggi(righe, pesi)
    ordinati = sorted([r for r in righe if r["score"] is not None], key=lambda r: -r["score"])

    def riga_out(r):
        return {"ticker": r["ticker"], "nome": r["nome"], "settore": r["sector"], "industria": r["industry"], "paese": r["country"],
                "valuta": r["d"].get("currency"), "prezzo": clean(r["d"].get("currentPrice"), 2),
                "cap_mld": clean((num(r["d"].get("marketCap")) or 0) / 1e9, 1), "score": r["score"], "fattori": r["fattori"],
                "metriche": clean(r["m"], 4), "avvisi": r["avvisi"]}

    top = [riga_out(r) for r in ordinati[:30]]
    scelti = ordinati[: mandato["n_candidati"]]
    nomi_scelti = {r["ticker"] for r in scelti}
    for w in watch:   # watchlist: sempre in dettaglio, anche se non nell'universo
        r = next((x for x in righe if x["ticker"] == w), None)
        if not r:
            d = info_veloce(w)
            if d:
                r = {"ticker": w, "nome": d.get("longName") or w, "sector": d.get("sector") or "n.d.", "industry": d.get("industry"),
                     "country": d.get("country"), "d": d, "m": metriche(d), "fattori": {}, "score": None, "avvisi": []}
        if r and r["ticker"] not in nomi_scelti:
            scelti.append(r)
            nomi_scelti.add(r["ticker"])

    candidati = []
    for r in scelti:
        print("Dettaglio:", r["ticker"], r["nome"])
        o = riga_out(r)
        o["fonte_dati"] = "Yahoo Finance (yfinance): dati ritardati, possibili errori; da verificare sui bilanci ufficiali"
        o["concorrenti"] = concorrenti(r, righe)
        o["dettaglio"] = clean(dettaglio(r["ticker"], r["d"]), 4)
        o["campi_grezzi"] = clean({k: r["d"].get(k) for k in CAMPI if k not in ("shortName", "longName")}, 4)
        candidati.append(o)
        time.sleep(1.0)

    payload = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "mandato": mandato,
        "universo": {"fonte_usa": fonte_usa, "titoli_in_elenco": len(univ), "validi": len(righe), "senza_dati": len(errori),
                     "esempi_senza_dati": errori[:15]},
        "metodo": ("Punteggio 0-100 = media pesata di sei fattori (valore, qualita', crescita, prezzo, consenso, rischio); "
                   "ogni metrica e' un percentile rispetto ai titoli dello stesso settore (o all'universo se il settore ha meno di 8 titoli). "
                   "E' un modo per ordinare i titoli da guardare, non un giudizio di acquisto."),
        "pesi": pesi,
        "mediane_settore": mediane_settore(righe),
        "classifica_top30": top,
        "candidati": candidati,
    }
    testo = json.dumps(clean(payload), ensure_ascii=False)
    print(f"Dati pronti: {len(testo)/1024:.0f} KB, {len(candidati)} candidati")
    if args.dry:
        out = os.path.join(os.environ.get("RESEARCH_OUT", "."), "research_data_prova.json")
        open(out, "w", encoding="utf-8").write(testo)
        print("Prova (non scritto nel database):", out)
        return
    sb.table("settings").upsert([{"key": "research_data", "value": testo}], on_conflict="key").execute()
    print("Salvato in settings.research_data")


if __name__ == "__main__":
    main()
