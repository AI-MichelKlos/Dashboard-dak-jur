#!/usr/bin/env python3
"""Update the JUR dashboard from validated official Jobindsats API series."""
from __future__ import annotations
import json, math, re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import os, urllib.error, urllib.request

BASE=Path(__file__).resolve().parents[1]
DATA_PATH=BASE/'data/dashboard-data.json'; HTML_PATH=BASE/'index.html'
DATA_START='const DATA='; DATA_END=';\nconst C='; API_ROOT='https://api.jobindsats.dk/v3'
AKASSE_NAMES={
'A-kassen A&Til':'A-kassen A&Til','A-kassen Ase':'ASE','A-kassen Frie':'A-kassen Frie',
'A-kassen for Journalistik, Komm. og Sprog':'A-kassen for Journalistik, Kommunikation & Sprog',
'Akademikernes A-kasse':'Akademikernes A-kasse','BUPL A-kasse':'Børne- og Ungdomspædagogernes Landsdækkende A-kasse',
'CA A-kasse':'CA A-kasse & Karriereudvikling','Det Faglige Hus A-kasse':'Det Faglige Hus - A-kasse',
'Din Faglige A-Kasse':'Din Faglige A-kasse','Din Sundhedsfaglige A-kasse':'Din Sundhedsfaglige A-kasse',
'FOAs A-kasse':'FOAs A-kasse','Faglig Fælles (3F) A-kasse':'Faglig Fælles A-kasse','HK /Danmarks A-kasse':'HK A-kasse',
'Kristelig A-Kasse':'Kristelig A-kasse','Lederne A-kasse':'Lederne A-kasse','Lærernes A-kasse':'Lærernes a-kasse',
'Magistrenes A-kasse':'Magistrenes A-kasse','Metalarbejdernes A-Kasse':'Metal A-kasse','Min A-kasse':'Min A-kasse',
'Socialpædagogernes A-Kasse':'Socialpædagogernes A-kasse','Teknikernes A-Kasse':'Teknikernes A-kasse'}

def api_get(path):
 token=os.environ.get('JOBINDSATS_API_TOKEN')
 if not token: raise RuntimeError('JOBINDSATS_API_TOKEN mangler')
 req=urllib.request.Request(f"{API_ROOT}/{path.lstrip('/')}",headers={'Accept':'application/json','Authorization':f'Bearer {token}','User-Agent':'Danske-A-kasser-jur-dashboard/1.0'})
 try:
  with urllib.request.urlopen(req,timeout=60) as res:return json.loads(res.read().decode('utf-8'))
 except urllib.error.HTTPError as exc:
  detail=exc.read().decode('utf-8',errors='replace');raise RuntimeError(f'Jobindsats returnerede HTTP {exc.code}: {detail[:300]}') from exc

def records(path):
 r=api_get(path); cols=r.get('columns'); rows=r.get('rows')
 if not isinstance(cols,list) or not isinstance(rows,list): raise RuntimeError('Jobindsats svarede ikke med columns og rows')
 return [dict(zip(cols,row)) for row in rows]

def num(v):
 if v is None or isinstance(v,bool): return None
 if isinstance(v,(int,float)): x=float(v)
 else:
  t=str(v).strip().replace('\xa0','').replace(' ','')
  if not t or t in {'-','..'}: return None
  x=float(t.replace('.','').replace(',','.') if ',' in t else t)
 if not math.isfinite(x): return None
 return int(x) if x.is_integer() else round(x,4)

def year_ago(p):
 m=re.fullmatch(r'(\d{4})(M\d{2}|Q\d{2})',p); return f'{int(m.group(1))-1}{m.group(2)}' if m else ''

def kpi(sec,values):
 valid=[(str(p),num(v)) for p,v in zip(sec['labels'],values) if num(v) is not None]
 if not valid:return
 p,v=valid[-1]; y=year_ago(p); lookup=dict(valid)
 sec['kpi']={'period':p,'value':v,'lastYearPeriod':y,'lastYearValue':lookup.get(y),'unit':sec.get('kpi',{}).get('unit','count')}

def merge_arrays(sec,updates):
 old_labels=list(sec['labels']); labels=sorted(set(old_labels)|{p for p in updates if not old_labels or p>=old_labels[0]})
 keys={x for v in updates.values() for x in v}|{x for x,v in sec.items() if isinstance(v,list) and x!='labels'}
 old={p:{x:sec[x][i] if i<len(sec[x]) else None for x in keys if x in sec} for i,p in enumerate(old_labels)}
 for p,v in updates.items():
  if p in labels: old.setdefault(p,{}).update(v)
 sec['labels']=labels
 for x in keys: sec[x]=[old.get(p,{}).get(x) for p in labels]

def merge_named(sec,updates):
 old_labels=list(sec['labels']); labels=sorted(set(old_labels)|{p for p in updates if not old_labels or p>=old_labels[0]})
 combined={n:dict(zip(old_labels,v)) for n,v in sec['series'].items()}
 for p,vals in updates.items():
  if p in labels:
   for n,v in vals.items(): combined.setdefault(n,{})[p]=v
 sec['labels']=labels; sec['series']={n:[combined[n].get(p) for p in labels] for n in sec['series']}

def merge_akasse(sec,rows,column):
 old_labels=list(sec['labels']); grouped=defaultdict(dict)
 for row in rows:
  name=AKASSE_NAMES.get(row.get('A-kasse'))
  if name: grouped[str(row['Periode'])][name]=num(row.get(column))
 labels=sorted(set(old_labels)|{p for p in grouped if not old_labels or p>=old_labels[0]})
 combined={n:dict(zip(old_labels,v)) for n,v in sec['byAkasse'].items()}
 for p,vals in grouped.items():
  for n,v in vals.items(): combined.setdefault(n,{})[p]=v
 sec['labels']=labels; sec['byAkasse']={n:[combined.get(n,{}).get(p) for p in labels] for n in sec['byAkasse']}
 old_total=dict(zip(old_labels,sec['total'])); totals=[]
 for p in labels:
  vals=[combined.get(n,{}).get(p) for n in sec['byAkasse']]
  totals.append(round(sum(v for v in vals if v is not None)) if any(v is not None for v in vals) else old_total.get(p))
 sec['total']=totals; kpi(sec,totals)

def refresh_unemployment(d):
 merge_akasse(d['sections']['unemploymentAkasser'],records('data/y25i01?mgroup.*=*&period.M=latest:120&hierarchy._nykom=/&hierarchy._ygrpi09=/&hierarchy._akassebl=*&format=json'),'Antal ledige fuldtidspersoner')

def refresh_longterm(d):
 merge_akasse(d['sections']['longTermUnemployment'],records('data/y25i09?mgroup.*=*&period.M=latest:120&hierarchy._nykom=/&hierarchy._ygrpi09=/&hierarchy._akassebl=*&format=json'),'Antal langtidsledige fuldtidspersoner')

def refresh_activation(d):
 rows=records('data/y01c01?mgroup.*=*&period.M=latest:120&hierarchy._nykom=/&hierarchy._akassedp=/&hierarchy._tilb_2ptv=*&format=json')
 names={'Tilbud i alt':'Tilbud i alt','Ordinær uddannelse i alt':'Ordinær uddannelse','Øvrige vejlednings- og opkvalificeringsforløb':'Øvrig vejl./opkval. (ØVO)','Ansættelse med løntilskud i alt':'Løntilskud','Virksomhedspraktik i alt':'Virksomhedspraktik','Nytteindsats i alt':'Nytteindsats'}; updates=defaultdict(dict)
 for r in rows:
  n=names.get(r.get('Tilbud'))
  if n: updates[str(r['Periode'])][n]=num(r.get('Antal fuldtidsaktiverede'))
 sec=d['sections']['activationOffers']; merge_named(sec,updates); kpi(sec,sec['series']['Tilbud i alt'])

def refresh_notices(d):
 rows=records('data/y25i05?mgroup.*=*&period.M=latest:120&hierarchy._nykom=/&format=json'); sec=d['sections']['notices']; merge_arrays(sec,{str(r['Periode']):{'total':num(r.get('Varslinger, antal personer'))} for r in rows}); kpi(sec,sec['total'])

def refresh_worksharing(d):
 rows=records('data/y25i06?mgroup.*=*&period.M=latest:120&hierarchy._nykom=/&hierarchy._var13uger=*&format=json'); updates=defaultdict(dict)
 for r in rows:
  key='under13Weeks' if 'op til 13' in str(r.get('Arbejdsfordelingstype','')) else 'over13Weeks'; updates[str(r['Periode'])][key]=num(r.get('Antal personer'))
 for v in updates.values():
  if v.get('under13Weeks') is not None and v.get('over13Weeks') is not None:v['total']=v['under13Weeks']+v['over13Weeks']
 sec=d['sections']['workSharing']; merge_arrays(sec,updates); kpi(sec,sec['total'])

def refresh_graduates(d):
 merge_akasse(d['sections']['graduateUnemployed'],records('data/y01dia02?mgroup.*=*&period.M=latest:120&hierarchy._nykom=/&hierarchy._akassedp=*&format=json'),'Antal dimittendledige fuldtidspersoner')

def refresh_expired(d):
 rows=records('data/y01ud01di?mgroup.*=*&period.M=latest:120&hierarchy._hele_landet=/&hierarchy._akassedp=/&hierarchy._dimittend=*&hierarchy._forlang=/&format=json'); updates=defaultdict(dict)
 for r in rows: updates[str(r['Periode'])][str(r['Dimittend'])]=num(r.get('Antal personer med opbrugt dagpengeret'))
 sec=d['sections']['graduateExpiredBenefits']; merge_named(sec,updates); kpi(sec,sec['series']['Ledige i alt'])

def refresh_sanctions(d):
 rows=records('data/y01h01?mgroup.*=*&period.Q=latest:40&hierarchy._nykom=/&hierarchy._akassedp=*&format=json')
 cols={'total':'Antal sanktioner i alt','excludedPeriod':'Antal sanktioner fordelt på type: Udelukkes fra dagpenge i en periode','quarantine':'Antal sanktioner fordelt på type: Karantæne (selvforskyldt ledighed)','repetition':'Antal sanktioner fordelt på type: Gentagelsesvirkning (arbejdskrav)','other':'Antal sanktioner fordelt på type: Andre (arbejdskrav)','share':'Andel sanktionerede ledige'}
 sec=d['sections']['sanctions']; old=list(sec['labels']); labels=sorted(set(old)|{str(r['Periode']) for r in rows if str(r['Periode'])>=old[0]}); series={x:dict(zip(old,sec['series'][x])) for x in cols}; by={n:{x:dict(zip(old,v[x])) for x in cols} for n,v in sec['byAkasse'].items()}
 for r in rows:
  p=str(r['Periode']); name=r.get('A-kasse'); target=series if name=='A-kasse i alt' else by.get(AKASSE_NAMES.get(name))
  if target:
   for x,c in cols.items(): target[x][p]=num(r.get(c))
 sec['labels']=labels; sec['series']={x:[v.get(p) for p in labels] for x,v in series.items()}; sec['byAkasse']={n:{x:[v[x].get(p) for p in labels] for x in cols} for n,v in by.items()}; kpi(sec,sec['series']['total'])

# --- Forgæves rekrutteringer (Jobindsats y25i14) ---
import time as _time, unicodedata as _ud
RECRUITMENT_TABLE='y25i14'
_direct_api_get=api_get  # uden periodekomprimering, så hele historikken kan hentes

def _norm(v):
 t=_ud.normalize('NFKD',str(v)); t=''.join(c for c in t if not _ud.combining(c)).lower()
 return t.replace('æ','ae').replace('ø','oe').replace('å','aa')

def _walk(v):
 if isinstance(v,dict):
  yield v
  for c in v.values(): yield from _walk(c)
 elif isinstance(v,list):
  for c in v: yield from _walk(c)

def _direct_records(path,attempts=3):
 last=None
 for i in range(attempts):
  try:
   r=_direct_api_get(path); cols=r.get('columns'); rows=r.get('rows')
   if not isinstance(cols,list) or not isinstance(rows,list): raise RuntimeError('Jobindsats svarede ikke med columns og rows')
   return [dict(zip(cols,row)) for row in rows]
  except Exception as exc:
   last=exc; m=re.search(r'only (\d+) periods are available',str(exc))
   if m: path=re.sub(r'period\.M=latest:\d+',f'period.M=latest:{m.group(1)}',path,count=1); continue
   if i<attempts-1: _time.sleep(15*(i+1))
 raise RuntimeError(f'Jobindsats-kald fejlede: {path}: {last}')

def _hierarchies(meta):
 ids=set()
 for item in _walk(meta):
  for k,v in item.items():
   for c in (k,v):
    if isinstance(c,str) and re.fullmatch(r'_[A-Za-z0-9_]+',c): ids.add(c)
 return ids

def _occupation_hierarchy(meta,ids):
 for item in _walk(meta):
  if 'stillingsbetegn' not in _norm(json.dumps(item,ensure_ascii=False)): continue
  local={c for k,v in item.items() for c in (k,v) if isinstance(c,str) and re.fullmatch(r'_[A-Za-z0-9_]+',c)}
  pref=sorted(local,key=lambda x:('stilling' not in x.lower(),len(x)))
  if pref: return pref[0]
 pref=sorted((x for x in ids if 'stilling' in x.lower()),key=len)
 if pref: return pref[0]
 raise RuntimeError('Kunne ikke finde hierarkiet for stillingsbetegnelser')

def _column(rows,alternatives,exclude=()):
 cols=list(rows[0]) if rows else []
 for inc in alternatives:
  for c in cols:
   n=_norm(c)
   if all(t in n for t in inc) and not any(t in n for t in exclude): return c
 raise RuntimeError(f'Kunne ikke finde kolonne {alternatives}. Kolonner: {cols}')

def refresh_recruitment(d):
 meta=_direct_api_get(f'table/{RECRUITMENT_TABLE}?format=json'); ids=_hierarchies(meta)
 area=next((a for a in ('_nykom','_reko','_region') if a in ids),None)
 if area is None: raise RuntimeError(f'Intet områdehierarki i {RECRUITMENT_TABLE}: {sorted(ids)}')
 occ=_occupation_hierarchy(meta,ids)
 base=f'data/{RECRUITMENT_TABLE}?mgroup.*=*&hierarchy.{area}=/'
 nat=_direct_records(f'{base}&period.M=latest:120&format=json')
 count_alts=(('ubesatte','rekrutteringsforsoeg'),('forgaeves','rekrutteringsforsoeg'))
 cnt=_column(nat,count_alts,('andel','rate'))
 share=_column(nat,(('andel','ubesatte','rekrutteringsforsoeg'),))
 lackq=_column(nat,(('antal','besat','manglende','kvalifikation'),),('andel',))
 attempts=_column(nat,(('rekrutteringsforsoeg',),),('andel','antal','ubesatte','besat'))
 series={}
 for r in nat:
  v=num(r.get(share))
  if v is not None and abs(v)<=1: v=round(v*100,4)
  a,b,t=num(r.get(cnt)),num(r.get(lackq)),num(r.get(attempts))
  # FRR = (ubesatte + besat med manglende kvalifikationer) / rekrutteringsforsøg, som STAR's tidligere opgørelse
  frr=round((a+b)/t*100,1) if None not in (a,b,t) and t else None
  series[str(r['Periode'])]=(a,v,frr)
 labels=sorted(series)
 if len(labels)<8: raise RuntimeError(f'Jobindsats returnerede kun {len(labels)} perioder for {RECRUITMENT_TABLE}')
 occ_rows=_direct_records(f'{base}&hierarchy.{occ}=*&period.M=latest:3&format=json')
 occ_col=_column(occ_rows,(('stillingsbetegn',),)); occ_cnt=_column(occ_rows,count_alts,('andel','rate'))
 latest=max(str(r['Periode']) for r in occ_rows); tops=[]
 for r in occ_rows:
  if str(r['Periode'])!=latest: continue
  m=re.fullmatch(r'\(\d{4}(?:\.\d+)?\)\s*(.+)',str(r.get(occ_col,'')).strip()); v=num(r.get(occ_cnt))
  if m and v is not None: tops.append({'name':m.group(1).strip(),'value':v})
 tops=sorted(tops,key=lambda x:x['value'],reverse=True)[:15]
 if len(tops)<15: raise RuntimeError(f'Jobindsats returnerede kun {len(tops)} stillinger')
 sec=d['sections']['failedRecruitment']
 # Hele serien erstattes med Jobindsats-tal, så gamle Excel-tal ikke blandes ind.
 sec['labels']=labels; sec['notFilled']=[series[p][0] for p in labels]; sec['shareNotFilled']=[series[p][1] for p in labels]
 sec['frr']=[series[p][2] for p in labels]
 if sum(x is not None for x in sec['frr'])<8: raise RuntimeError('Kunne ikke beregne FRR for nok perioder')
 sec['topPeriod']=latest; sec['topOccupations']=tops
 sec['source']=f'Jobindsats API v3 ({RECRUITMENT_TABLE})'
 kpi(sec,sec['notFilled'])

def load_data():
 if DATA_PATH.exists():return json.loads(DATA_PATH.read_text(encoding='utf-8')),True
 html=HTML_PATH.read_text(encoding='utf-8'); a=html.find(DATA_START); b=html.find(DATA_END,a)
 if a<0 or b<0:raise RuntimeError('Kunne ikke udlæse DATA-blokken fra index.html')
 return json.loads(html[a+len(DATA_START):b]),False

def render(data):
 html=HTML_PATH.read_text(encoding='utf-8'); a=html.find(DATA_START); b=html.find(DATA_END,a)
 if a<0 or b<0:raise RuntimeError('Kunne ikke finde DATA-blokken i index.html')
 payload=json.dumps(data,ensure_ascii=False,separators=(',',':')); HTML_PATH.write_text(html[:a+len(DATA_START)]+payload+html[b:],encoding='utf-8')

def main():
 data,had=load_data(); before=json.dumps(data,ensure_ascii=False,sort_keys=True)
 for fn in (refresh_unemployment,refresh_longterm,refresh_activation,refresh_notices,refresh_worksharing,refresh_graduates,refresh_expired,refresh_sanctions,refresh_recruitment):fn(data)
 if before==json.dumps(data,ensure_ascii=False,sort_keys=True) and had: print('Ingen nye eller ændrede Jobindsats-tal.'); return
 now=datetime.now(ZoneInfo('Europe/Copenhagen')); months=['januar','februar','marts','april','maj','juni','juli','august','september','oktober','november','december']; data['meta']['versionDate']=f'{now.day}. {months[now.month-1]} {now.year}'; data['meta']['sourceFile']='Officielle API-kilder med tidligere Excel-data som fallback'
 DATA_PATH.parent.mkdir(parents=True,exist_ok=True); DATA_PATH.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); render(data); print(f"JUR-dashboardet er opdateret: {data['meta']['versionDate']}.")
if __name__=='__main__':main()
