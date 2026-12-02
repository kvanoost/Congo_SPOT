"""Stage local historical inventory and ingest separately authorized GeoTIFFs into Drive.
No network imagery retrieval. Run on Windows or Colab with explicit paths.
"""
import argparse, csv, hashlib, json, shutil, os
from pathlib import Path
import pandas as pd

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--site',default='G2001')
p.add_argument('--work',type=Path,default=Path('.'))
p.add_argument('--archive',type=Path,required=True)
p.add_argument('--image',type=Path)
p.add_argument('--provider',choices=['TM','Wayback','Other'])
p.add_argument('--date')
p.add_argument('--permission-reference',help='Documented permission covering storage and external ML')
a=p.parse_args()
import re
if not re.fullmatch(r'G\d+',a.site): p.error('Invalid site')
root=a.archive/a.site
for d in ['inputs','inventory','imagery/TM','imagery/Wayback','imagery/Other','predictions']:
    (root/d).mkdir(parents=True,exist_ok=True)
def copy_atomic(src,dst):
    if dst.exists():
        if hashlib.sha256(src.read_bytes()).digest()==hashlib.sha256(dst.read_bytes()).digest(): return
        raise FileExistsError(f'Existing different file: {dst}')
    tmp=dst.with_name(dst.name+'.partial')
    shutil.copy2(src,tmp);os.replace(tmp,dst)
for name in [a.site+'.kml','site_reference_observations.csv']:
    src=a.work/name
    if src.is_file(): copy_atomic(src,root/'inputs'/name)
for src in (a.work/'results'/a.site).glob('*'):
    if src.is_file() and src.suffix in ['.csv','.geojson','.json','.log'] and '.partial.' not in src.name:
        copy_atomic(src,root/'inventory'/src.name)
manifest=root/'acquisition_manifest.csv'
fields=['site','provider','acquisition_date','relative_path','sha256','crs','width','height','pixel_x','pixel_y','bands','permission_reference']
if not manifest.exists():
    with manifest.open('w',newline='',encoding='utf-8') as f: csv.DictWriter(f,fieldnames=fields).writeheader()
if a.image:
    if not (a.provider and a.date and a.permission_reference): p.error('Image ingestion requires provider, date and documented permission covering storage and external ML')
    from datetime import date
    date.fromisoformat(a.date)
    import rasterio
    if not a.image.is_file(): raise FileNotFoundError(a.image)
    with rasterio.open(a.image) as ds:
        if ds.driver!='GTiff' or not ds.crs or ds.count<3 or ds.width<1 or ds.height<1: raise ValueError('Expected georeferenced RGB GeoTIFF')
        if not ds.dataset_mask().any(): raise ValueError('No valid raster pixels')
        meta=dict(crs=str(ds.crs),width=ds.width,height=ds.height,pixel_x=ds.res[0],pixel_y=ds.res[1],bands=ds.count)
    dst=root/'imagery'/a.provider/f'{a.date}.tif'
    with a.image.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
    row=dict(site=a.site,provider=a.provider,acquisition_date=a.date,relative_path=dst.relative_to(root).as_posix(),sha256=digest,permission_reference=a.permission_reference,**meta)
    old=pd.read_csv(manifest,dtype=str)
    match=old[(old.provider==a.provider)&(old.acquisition_date==a.date)]
    if len(match) and not (match.sha256==digest).all(): raise ValueError('Conflicting acquisition already registered')
    copy_atomic(a.image,dst)
    if not len(match):
        with manifest.open('a',newline='',encoding='utf-8') as f: csv.DictWriter(f,fieldnames=fields).writerow(row)
    print('Registered',dst)
print('Archive:',root)
print('No provider requests made. Exact date and native resolution require independent source verification.')
