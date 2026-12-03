"""Download exact-date benchmark RGB only where provider authorization permits.
Windows local execution. Never overwrite current benchmark imagery.
"""
import argparse,csv,subprocess
from pathlib import Path
import rasterio

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--root',required=True,type=Path)
p.add_argument('--exe',required=True,type=Path)
p.add_argument('--zoom',type=int,default=19)
p.add_argument('--area')
p.add_argument('--date')
p.add_argument('--authorized-download',action='store_true')
p.add_argument('--execute',action='store_true')
a=p.parse_args()
root=a.root.resolve()
exe=a.exe.resolve()
assert exe.is_file(),exe
with (root/'benchmark_download_manifest.csv').open(newline='',encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
rows=[r for r in rows if (not a.area or r['area_id']==a.area) and (not a.date or r['date']==a.date)]
assert rows,'No matching acquisition'
# TM only: legacy Wayback requires its own authorized access workflow.
for r in rows:
    area,date,provider=r['area_id'],r['date'],r['provider']
    if provider!='TM':
        print('SKIP legacy provider:',area,date,provider,flush=True)
        continue
    roi=root/r['roi']
    assert roi.is_file(),roi
    # Incoming staging is deliberately separate from finalized RGB.
    dest=root/'incoming_highres'/area/f'z{a.zoom}'/f'{date}.tif'
    tmp=dest.with_name(dest.stem+'.partial.tif')
    cmd=[str(exe),'download','--provider=TM',f'--date={date}','--exact-date',
         f'--zoom={a.zoom}',f'--region-file={roi}',f'--target-sr=EPSG:{r["epsg"]}',
         '--of=GTiff','--co=PHOTOMETRIC=RGB','--co=COMPRESS=LZW','--co=TILED=YES',
         '--parallel=2',f'--output={tmp}']
    print(area,date,'zoom',a.zoom,'->',dest,flush=True)
    if not a.execute:continue
    if not a.authorized_download:p.error('Confirm imagery provider authorization before executing downloads')
    if dest.exists():
        with rasterio.open(dest) as ds:
            assert ds.count>=3 and ds.crs.to_epsg()==int(r['epsg'])
            print('Existing:',ds.shape,ds.res,flush=True)
        continue
    dest.parent.mkdir(parents=True,exist_ok=True)
    if tmp.exists():tmp.unlink()
    try:
        subprocess.run(cmd,check=True)
        with rasterio.open(tmp) as ds:
            assert ds.count>=3 and ds.crs.to_epsg()==int(r['epsg'])
            print('Downloaded:',ds.shape,ds.res,flush=True)
        tmp.replace(dest)
    except (subprocess.CalledProcessError,OSError,AssertionError,rasterio.errors.RasterioError) as e:
        print('FAILED:',area,date,e,flush=True)
        if tmp.exists():tmp.unlink()
        continue
print('Finished' if a.execute else 'Dry run: no imagery downloaded.')
