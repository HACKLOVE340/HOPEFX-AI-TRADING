#!/usr/bin/env python3
"""Fetch and validate the complete bar-timeframe candidate set.

The script writes datasets outside the repository by default. It never changes
SIGNAL_ENGINE_SYMBOLS and never treats missing provider data as synthetic data.
Twelve Data supports 1min through 1month intervals with a maximum outputsize
of 5000 points per request; the report records that limit for every file.
"""
from __future__ import annotations
import argparse, json, os, time
from datetime import datetime, timezone
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pandas as pd
from dotenv import load_dotenv
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.symbol_universe import TRAINING_UNIVERSE
from ml.timeframe_contract import normalize_timeframe, validate_closed_ohlcv

UTC=timezone.utc
BARS={"M1":"1min","M5":"5min","M15":"15min","M30":"30min","H1":"1h","H4":"4h","D1":"1day","W1":"1week","MN1":"1month"}
SYMBOLS={
 "XAU_USD":"XAU/USD","XAG_USD":"XAG/USD","EUR_USD":"EUR/USD","GBP_USD":"GBP/USD","USD_JPY":"USD/JPY",
 "AUD_USD":"AUD/USD","NZD_USD":"NZD/USD","USD_CAD":"USD/CAD","USD_CHF":"USD/CHF","BTC_USD":"BTC/USD","ETH_USD":"ETH/USD",
 "CL_F":"WTI/USD","SI_F":"XAG/USD","GC_F":"XAU/USD",
}

def fetch(symbol:str, interval:str, apikey:str, outputsize:int=5000)->pd.DataFrame:
    query=urlencode({"symbol":symbol,"interval":interval,"outputsize":outputsize,"order":"asc","timezone":"UTC","apikey":apikey})
    req=Request("https://api.twelvedata.com/time_series?"+query,headers={"User-Agent":"hopefx-mtf-fetch/1.0"})
    for attempt in range(5):
        try:
            with urlopen(req,timeout=45) as response: body=json.loads(response.read().decode("utf-8"))
            break
        except HTTPError as exc:
            if exc.code != 429 or attempt == 4: raise
            time.sleep(60 * (attempt + 1))
    if body.get("status")=="error" or "values" not in body: raise RuntimeError(str({k:body.get(k) for k in ("code","message","status")}))
    df=pd.DataFrame(body["values"])
    df=df.rename(columns={"datetime":"timestamp"})
    df["timestamp"]=pd.to_datetime(df["timestamp"],utc=True,errors="coerce")
    for col in ("open","high","low","close","volume"):
        if col not in df: df[col]=0.0
        df[col]=pd.to_numeric(df[col],errors="coerce")
    return df.set_index("timestamp")[['open','high','low','close','volume']].sort_index().dropna()

def main()->int:
    parser=argparse.ArgumentParser(); parser.add_argument("--output",default="/home/ubuntu/jobs/mtf-provider-fetch-latest"); parser.add_argument("--sleep",type=float,default=1.1); parser.add_argument("--max-points",type=int,default=5000); args=parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1]/'.env')
    key=os.getenv('TWELVE_API_KEY','').strip()
    if not key: raise SystemExit('TWELVE_API_KEY is not configured')
    out=Path(args.output); out.mkdir(parents=True,exist_ok=True)
    report={'generated_at':datetime.now(UTC).isoformat(),'provider':'Twelve Data','max_points_per_request':args.max_points,'symbols':list(TRAINING_UNIVERSE),'bar_timeframes':list(BARS),'results':[]}
    cache: dict[tuple[str, str], pd.DataFrame] = {}
    for sym in TRAINING_UNIVERSE:
        provider_symbol=SYMBOLS.get(sym)
        for tf,interval in BARS.items():
            rec={'symbol':sym,'provider_symbol':provider_symbol,'timeframe':tf,'interval':interval,'status':'unavailable','rows':0,'max_points':args.max_points}
            if provider_symbol is None:
                rec['reason']='no provider mapping'; report['results'].append(rec); continue
            try:
                cache_key=(provider_symbol,interval)
                if cache_key not in cache:
                    cache[cache_key]=fetch(provider_symbol,interval,key,args.max_points)
                frame=cache[cache_key].copy()
                summary=validate_closed_ohlcv(frame.copy(),tf,now=pd.Timestamp.now(tz='UTC'))
                frame.to_csv(out/f'{sym}_{tf}.csv')
                rec.update({'status':'ok','rows':summary['rows'],'start':summary['start'],'end':summary['end'],'gaps_gt_1_5x':summary['gaps_gt_1_5x']})
            except Exception as exc:
                rec['reason']=f'{type(exc).__name__}: {exc}'
            report['results'].append(rec); print(sym,tf,rec['status'],rec['rows'],rec.get('reason',''),flush=True); time.sleep(max(0,args.sleep))
    report['summary']={'ok':sum(r['status']=='ok' for r in report['results']),'total':len(report['results'])}
    (out/'coverage_report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report['summary']))
    return 0
if __name__=='__main__': raise SystemExit(main())
