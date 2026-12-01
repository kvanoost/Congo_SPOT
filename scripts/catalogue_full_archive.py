#!/usr/bin/env python3
"""Read only TIFF metadata on LaCie; write a compact local CSV catalogue."""
import argparse,csv,json,re
from pathlib import Path
from datetime import datetime
import rasterio
from rasterio.warp import transform

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=Path("/Volumes/LaCie/From_Patrick/ssa_samples_v2"))
    p.add_argument("--output",type=Path,default=Path.home()/"Congo_SPOT"/"spot_full_catalogue.csv")
    a=p.parse_args()
    if not a.root.is_dir():raise SystemExit("Archive not mounted: "+str(a.root))
    files=sorted(f for f in a.root.rglob("*") if f.is_file() and f.suffix.lower() in (".tif",".tiff") and not f.name.startswith("."))
    if not files:raise SystemExit("No TIFFs found")
    fields=["source_path","reference_year","date","bytes","crs","width","height","bands","asset","footprint_json","error"]
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp")
    total=ok=0
    with tmp.open("w",newline="") as out:
        w=csv.DictWriter(out,fieldnames=fields);w.writeheader()
        for i,f in enumerate(files,1):
            rel=f.relative_to(a.root).as_posix()
            size=f.stat().st_size;total+=size
            row=dict(source_path=rel,reference_year=rel.split("/")[0],bytes=size)
            try:
                date=datetime.strptime(f.stem.rsplit("_",1)[-1],"%Y%m%d").date()
                row["date"]=str(date)
                row["asset"]="projects/tropsedslu/assets/SPOT/"+rel.replace("/","_").removesuffix(".tif")
                with rasterio.open(f) as ds:
                    if not ds.crs:raise ValueError("Missing CRS")
                    row.update(crs=ds.crs.to_string(),width=ds.width,height=ds.height,bands=ds.count)
                    # Densify each raster edge in pixel coordinates; no pixel reads.
                    import numpy as np
                    corners=[(0,0),(ds.width,0),(ds.width,ds.height),(0,ds.height),(0,0)]
                    xy=[]
                    for (x0,y0),(x1,y1) in zip(corners,corners[1:]):
                        xy.extend(ds.transform*(x0+t*(x1-x0),y0+t*(y1-y0)) for t in np.linspace(0,1,17,endpoint=False))
                    xy.append(xy[0])
                    lon,lat=transform(ds.crs,"EPSG:4326",[x for x,y in xy],[y for x,y in xy])
                    assert all(-180<=x<=180 for x in lon) and all(-90<=y<=90 for y in lat)
                    row["footprint_json"]=json.dumps({"type":"Polygon","coordinates":[list(zip(lon,lat))]},separators=(",",":"))
                ok+=1
            except Exception as e:row["error"]=str(e)
            w.writerow(row)
            if i%250==0:print(f"{i}/{len(files)} TIFFs | {ok} valid",flush=True)
    tmp.replace(a.output)
    print(f"Catalogue: {a.output}\nTIFFs: {len(files)} | valid: {ok} | errors: {len(files)-ok} | original bytes: {total} ({total/1e9:.3f} GB)",flush=True)
    print("No imagery copied or uploaded.")
if __name__=="__main__":main()
