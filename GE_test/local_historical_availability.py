"""Windows/local metadata-only pilot. No Google login, no raster downloads."""
import argparse, os, json, subprocess, re, time
from pathlib import Path
import xml.etree.ElementTree as ET
import pandas as pd
import geopandas as gpd
from shapely.geometry import Polygon
from shapely.ops import unary_union

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--exe',required=True,type=Path,help='Extracted GEHistoricalImagery Windows executable')
p.add_argument('--roi',required=True,type=Path)
p.add_argument('--reference',type=Path,help='Optional site_reference_observations.csv')
p.add_argument('--out',type=Path,default=Path('results'))
p.add_argument('--zoom',type=int,default=18)
p.add_argument('--provider',choices=['TM','Wayback','both'],default='TM')
p.add_argument('--authorized-metadata',action='store_true',help='Confirm provider permits this metadata access')
p.add_argument('--refresh',action='store_true')
p.add_argument('--min-coverage',type=float,default=.75,help='Strict minimum footprint fraction (greater than)')
p.add_argument('--min-gap-days',type=int,default=30,help='Preferred separation; allow closer dates for new change intervals')
p.add_argument('--min-reference-points',type=int,default=10)
p.add_argument('--max-dates',type=int,default=8)
p.add_argument('--existing-dates',nargs='*',default=None,help='Already processed acquisitions; defaults to four known dates for G2001 only')
p.add_argument('--all-reference-dates',action='store_true',help='Retain all eligible reference-matched acquisitions, without date cap or minimum separation')
a=p.parse_args()
if not 0<=a.min_coverage<1 or min(a.min_gap_days,a.min_reference_points,a.max_dates)<0:
    p.error('Invalid selection limits')

cfg=a
OUT=a.out.resolve(); OUT.mkdir(parents=True,exist_ok=True)
ROI=a.roi.resolve(); assert ROI.is_file(),ROI
ZOOM=a.zoom
CMD=[str(a.exe.resolve())]
assert a.exe.is_file(),a.exe
os.environ['GEHistoricalImagery_Cache']=str(OUT/'metadata_cache')
# Help is local; no provider request unless explicitly enabled.
h=subprocess.run(CMD+['availability','--help'],capture_output=True,text=True,timeout=60)
assert all(x in h.stdout+h.stderr for x in ['--region-file','--provider','--output','--zoom']),h.stdout+h.stderr
rings=ET.parse(ROI).getroot().findall('.//{*}Polygon/{*}outerBoundaryIs/{*}LinearRing/{*}coordinates')
assert len(rings)==1
poly=Polygon([tuple(map(float,v.split(',')[:2])) for v in rings[0].text.split()])
assert poly.is_valid
roi=gpd.GeoSeries([poly],crs=4326); metric=roi.estimate_utm_crs()
area=roi.to_crs(metric).area.iloc[0]/1e6
assert 2<=area<=100
print('ROI',ROI,'km2',area)

inventory_files={}
providers=['TM','Wayback'] if a.provider=='both' else [a.provider]
for provider in providers:
    f=OUT/f'{provider}_z{ZOOM}_availability.geojson'
    if f.exists() and not a.refresh:
        inventory_files[provider]=f
        continue
    if not a.authorized_metadata:
        print(provider,'metadata access not enabled; use --authorized-metadata only after authorization')
        continue
    tmp=f.with_suffix('.partial.geojson')
    tmp.unlink(missing_ok=True)
    args=CMD+['availability','--provider',provider,'--region-file',str(ROI),'--zoom',str(ZOOM),'--parallel','3','--output',str(tmp),'-q']
    started=time.monotonic()
    res=subprocess.run(args,capture_output=True,text=True,timeout=1800)
    log=res.stdout+'\n'+res.stderr
    (OUT/f'{provider}_z{ZOOM}_availability.log').write_text(log,encoding='utf-8')
    print(provider,'seconds',round(time.monotonic()-started,1),'return code',res.returncode)
    console_only = ('Saving availability data to GeoJSON Done!' in log and 'System.IO.IOException: The handle is invalid.' in log and 'OptionChooser' in log)
    if console_only and tmp.exists():
        print('GeoJSON saved before Windows console-menu error; validating output.')
    if res.returncode!=0 or not tmp.exists() or ('An error occurred:' in log and not console_only):
        print(log[-2000:]);continue
    raw=json.loads(tmp.read_text(encoding='utf-8-sig'))
    assert raw.get('type')=='FeatureCollection'
    tmp.replace(f);inventory_files[provider]=f
if not inventory_files:
    raise SystemExit('No inventory available. See logs or authorization instructions.')
def display(x):
    print(x.to_string(index=False))
# Normalize GeoJSON feature dates and geometry. Inspect schema before trusting results.
# If automatic detection fails, set DATE_FIELD explicitly from printed properties.
DATE_FIELD={'TM':None,'Wayback':None}
# v0.7.1 Wayback availability exports native EPSG:3857; GE expected WGS84.
SOURCE_CRS={'TM':'EPSG:4326','Wayback':'EPSG:3857'}
footprints={};rows=[]
for provider,f in inventory_files.items():
    raw=json.loads(f.read_text(encoding='utf-8-sig'))
    if not raw.get('features'): print(provider,'empty inventory');continue
    print(provider,'first properties',raw['features'][0].get('properties'),'CRS',raw.get('crs'))
    g=gpd.GeoDataFrame.from_features(raw['features'])
    field=DATE_FIELD[provider]
    if field is None:
        candidates=[c for c in g.columns if re.sub('[^a-z]','',c.lower()) in ['date','imagerydate','capturedate','acquisitiondate','imagedate']]
        assert len(candidates)==1, f'Set DATE_FIELD[{provider}] explicitly: {list(g.columns)}'
        field=candidates[0]
    assert 'release' not in field.lower() and 'layer' not in field.lower()
    d=pd.to_datetime(g[field],errors='coerce',utc=True)
    assert d.notna().all() and d.dt.year.between(1900,2100).all(), 'Unexpected date encoding; inspect raw data'
    g['date']=d.dt.strftime('%Y-%m-%d')
    g=g.set_crs(SOURCE_CRS[provider],allow_override=True).to_crs(metric)
    region=roi.to_crs(metric).iloc[0]
    for date,group in g.groupby('date'):
        geom=unary_union([x for x in group.geometry if x is not None and not x.is_empty]).intersection(region)
        if geom.is_empty:continue
        footprints[(provider,date)]=geom
        rows.append(dict(provider=provider,date=date,coverage=geom.area/region.area))
inv=pd.DataFrame(rows,columns=['provider','date','coverage'])
assert len(inv),'No normalized dates; enable authorized inventory or inspect schema'
display(inv.sort_values(['date','provider']))
inv.to_csv(OUT/'date_inventory.csv',index=False)

if a.reference:
    REF=a.reference
    if not REF.is_file(): raise FileNotFoundError(REF)
    ref=pd.read_csv(REF,dtype={'unit_id':str,'point_id':str})
    ref['month']=pd.to_datetime(dict(year=ref.target_year,month=ref.target_month,day=1)).dt.to_period('M').astype(str)
    ref['crop']=ref.land_cover_main5.eq('cropland')
    tr=ref[ref.label_source.astype(str).str.lower().eq('trajectory') & ref.target_year.between(2017,2025)].copy()
    counts=tr[tr.target_year.between(2017,2025)].groupby('unit_id').month.nunique()
    tr=tr[tr.unit_id.isin(counts[counts>=2].index)]
    tm=tr.groupby(['unit_id','month']).agg(crop=('crop','first'),nclass=('crop','nunique'),longitude=('longitude','first'),latitude=('latitude','first')).reset_index()
    tm=tm[tm.nclass==1]
    print('Labels',len(ref),'points',ref.point_id.nunique(),'trajectory units',tm.unit_id.nunique())
    EXISTING=a.existing_dates if a.existing_dates is not None else (['2018-05-28','2020-02-07','2020-11-21','2023-05-04'] if ROI.stem.upper()=='G2001' else [])
    from datetime import date
    for d in EXISTING: date.fromisoformat(d)
    print('Existing VHR dates (nominal full coverage anchors):', EXISTING)
    pts=gpd.GeoDataFrame(ref,geometry=gpd.points_from_xy(ref.longitude,ref.latitude),crs=4326).to_crs(metric)
    tp=gpd.GeoDataFrame(tm,geometry=gpd.points_from_xy(tm.longitude,tm.latitude),crs=4326).to_crs(metric)
    anchors=set((r.unit_id,r.month) for r in tm.itertuples() if r.month in {d[:7] for d in EXISTING})
    # Adjacent reference observations: changes are interval-censored.
    events=set()
    for uid,g in tm.sort_values('month').groupby('unit_id'):
        v=list(g.itertuples())
        for a,b in zip(v,v[1:]):
            if a.crop!=b.crop:events.add((uid,a.month,b.month))
    def covered_events(keys):
        return {e for e in events if (e[0],e[1]) in keys and (e[0],e[2]) in keys}
    keys_by={};state_by={};rank=[]
    for r in inv.itertuples():
        geom=footprints[(r.provider,r.date)]
        a=pts[(pts.month==r.date[:7])&pts.geometry.intersects(geom)]
        b=tp[(tp.month==r.date[:7])&tp.geometry.intersects(geom)]
        k=set(zip(b.unit_id,b.month));keys_by[(r.provider,r.date)]=k
        state_by[(r.provider,r.date)]=set(zip(a.point_id,a.month))
        rank.append(dict(provider=r.provider,date=r.date,coverage=r.coverage,state_points=a.point_id.nunique(),
            crop_points=a[a.crop].point_id.nunique(),noncrop_points=a[~a.crop].point_id.nunique(),
            snapshot_points=a[a.label_source.astype(str).str.lower().eq('snapshot')].point_id.nunique(),trajectory_units=b.unit_id.nunique(),new_endpoints=len(k-anchors),
            new_reference_events=len(covered_events(anchors|k)-covered_events(anchors))))
    ranking=pd.DataFrame(rank).sort_values(['new_reference_events','new_endpoints','state_points','coverage'],ascending=False)
    display(ranking);ranking.to_csv(OUT/'ranked_dates.csv',index=False)
    print('Same acquisition dates in both inventories:',sorted(set(inv[inv.provider=='TM'].date)&set(inv[inv.provider=='Wayback'].date)))
    # Greedy marginal selection: prioritize additional reference changes, then
    # temporally separated acquisitions, then novel trajectory and state support.
    # A close acquisition is retained only if it completes a new reference change.
    eligible=ranking[(ranking.coverage>cfg.min_coverage)&(ranking.state_points>=cfg.min_reference_points)&(~ranking.date.isin(EXISTING))].copy()
    print('Eligible new dates:',eligible.date.nunique())
    state_anchors=set(zip(ref.loc[ref.month.isin({d[:7] for d in EXISTING}),'point_id'],ref.loc[ref.month.isin({d[:7] for d in EXISTING}),'month']))
    plan=[]; seen=set(EXISTING); keys=set(anchors); state_keys=set(state_anchors)
    def metrics(r):
        k=keys_by[(r.provider,r.date)]
        sk=state_by[(r.provider,r.date)]
        gap=min((abs((date.fromisoformat(r.date)-date.fromisoformat(d)).days) for d in seen),default=100000)
        return (len(covered_events(keys|k)-covered_events(keys)),gap,len(k-keys),len(sk-state_keys))
    for _ in range(len(eligible) if cfg.all_reference_dates else cfg.max_dates):
        options=[]
        for r in eligible.itertuples():
            if r.date in seen: continue
            ev,gap,ep,sp=metrics(r)
            if not cfg.all_reference_dates and gap<cfg.min_gap_days and ev==0: continue
            if not cfg.all_reference_dates and ev+ep+sp==0: continue
            options.append(((ev,int(gap>=cfg.min_gap_days),ep,sp,r.coverage,r.date,r.provider),r))
        if not options: break
        _,best=max(options,key=lambda x:x[0])
        ev,gap,ep,sp=metrics(best)
        plan.append(dict(provider=best.provider,date=best.date,coverage=best.coverage,
            state_points=int(best.state_points),trajectory_units=int(best.trajectory_units),
            marginal_reference_events=ev,marginal_endpoints=ep,marginal_point_months=sp,
            nearest_existing_or_selected_days=None if not seen else gap,
            close_date_exception=gap<cfg.min_gap_days))
        seen.add(best.date);keys|=keys_by[(best.provider,best.date)];state_keys|=state_by[(best.provider,best.date)]
    display(pd.DataFrame(plan))
    print('New candidate reference change intervals:',len(covered_events(keys)-covered_events(anchors)))
    print('New distinct point-months:',len(state_keys-state_anchors),'new trajectory endpoints:',len(keys-anchors))
    (OUT/'proposed_plan.json').write_text(json.dumps(plan,indent=2))
    pd.DataFrame(plan,columns=['provider','date','coverage','state_points','trajectory_units','marginal_reference_events','marginal_endpoints','marginal_point_months','nearest_existing_or_selected_days','close_date_exception']).to_csv(OUT/'selected_dates.csv',index=False)
    (OUT/'selection_settings.json').write_text(json.dumps(dict(min_coverage=cfg.min_coverage,min_gap_days=cfg.min_gap_days,min_reference_points=cfg.min_reference_points,max_dates=cfg.max_dates,existing_dates=EXISTING,anchor_coverage='nominal_full_not_verified',method='all_reference_dates' if cfg.all_reference_dates else 'greedy_marginal'),indent=2))

print('Results:',OUT)
print('Metadata only; no imagery downloads.')
