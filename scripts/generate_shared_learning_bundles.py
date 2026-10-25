from __future__ import annotations
import hashlib,json,os,subprocess
from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database.models import Base
from ai.learning.experience_store import DurableExperienceStore
from ml.shared_learning import build_shared_learning_bundle_from_candles
BATCH=Path('/home/ubuntu/jobs/retrain-batched-14-symbol-20261024T175700Z/data'); MTF=Path('/home/ubuntu/jobs/mtf-provider-fetch-20261024T2006Z'); ROOT=Path('/home/ubuntu/jobs/shared-learning-bundles-20261025T0500Z'); STORES=Path('/home/ubuntu/jobs/shared-rl-stores-20261025T0152Z'); ROOT.mkdir(parents=True,exist_ok=True)
symbols=['XAU_USD','XAG_USD','EUR_USD','GBP_USD','USD_JPY','AUD_USD','NZD_USD','USD_CAD','USD_CHF','BTC_USD','ETH_USD','CL_F','SI_F','GC_F']
revision=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(); results=[]
for symbol in symbols:
 p=(MTF/f'{symbol}_H1.csv') if (MTF/f'{symbol}_H1.csv').exists() else (BATCH/f'{symbol}_H1.csv')
 try:
  df=pd.read_csv(p); df['timestamp']=pd.to_datetime(df['timestamp'],utc=True); df=df.sort_values('timestamp').drop_duplicates('timestamp'); candles=df.to_dict('records')
  bundle=build_shared_learning_bundle_from_candles(candles,tenant_id=f'hopefx:{symbol}',symbol=symbol,timeframe='H1',code_revision=revision,artifact_dir=ROOT/symbol,horizon_bars=1,min_move_atr=0.25,n_folds=5,initial_train_fraction=0.4,final_oos_fraction=0.2)
  db=STORES/f'{symbol}.sqlite3'; engine=create_engine(f'sqlite:///{db}',future=True); Base.metadata.create_all(engine); factory=sessionmaker(bind=engine,expire_on_commit=False); store=DurableExperienceStore(factory,tenant_id=f'hopefx:{symbol}'); persisted=store.persist_bundle(bundle); results.append({'symbol':symbol,'status':'persisted','manifest_id':bundle.manifest_id,'manifest_sha256':persisted.manifest_sha256,'source_candles':len(candles),'feature_rows':len(bundle.X),'matured_labels':int(bundle.y.notna().sum()),'oof_predictions':len(bundle.oof_predictions),'final_oos_predictions':len(bundle.holdout_predictions),'events_inserted':persisted.event_count,'evaluation':bundle.manifest['evaluation'],'promotion_state':bundle.manifest['promotion_state']})
 except Exception as exc: results.append({'symbol':symbol,'status':'failed','error':f'{type(exc).__name__}: {exc}'})
report={'schema':'shared-learning-bundle-generation-v1','candidate_only':True,'code_revision':revision,'results':results,'persisted_symbols':sum(r['status']=='persisted' for r in results),'failed_symbols':sum(r['status']=='failed' for r in results),'serving_model_overwrite':False,'promotion_state':'blocked'}
(ROOT/'generation_report.json').write_text(json.dumps(report,indent=2,default=str)+'\n'); print(json.dumps(report,indent=2,default=str))
