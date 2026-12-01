#!/usr/bin/env python3
"""Catalogue original filenames and infer footprints from a small verified header sample.
No raster pixel reads. No uploads. Groups failing calibration are explicitly unresolved."""
import argparse,csv,json,re,random
from pathlib import Path
from datetime import datetime
import numpy as np
import rasterio
from rasterio.warp import transform

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=Path("/Volumes/LaCie/From_Patrick/ssa_samples_v2"))
    p.add_argument("--output",type=Path,default=Path.home()/"Congo_SPOT"/"spot_filename_inventory.csv")
    a=p.parse_args()
    if not a.root.is_dir():raise SystemExit("Archive not mounted")
    groups={};rows=[]
    for f in sorted(a.root.rglob("*")):
        if f.suffix.lower() not in (".tif",".tiff") or f.name.startswith("."):continue
        rel=f.relative_to(a.root).as_posix()
        row=dict(source_path=rel,reference_year=rel.split("/")[0],filename=f.name,bytes=f.stat().st_size)
        rows.append(row)
        try:
            m=re.fullmatch(r"ssa_samples_v2_tile_(32[67]\d{2})_(-?\d+)_(-?\d+)_(\d{8})",f.stem)
            if not m:raise ValueError("Unexpected filename")
            epsg,ti,tj=map(int,m.groups()[:3])
            row.update(epsg=epsg,ti=ti,tj=tj,date=str(datetime.strptime(m[4],"%Y%m%d").date()))
            groups.setdefault((row["reference_year"],epsg),[]).append((f,row))
        except Exception as e:row["error"]=str(e)
    if not rows:raise SystemExit("No TIFFs found")
    rng=random.Random(42)
    for (year,epsg),items in sorted(groups.items()):
        # Use up to 12 geographically dispersed, deterministic sample headers.
        # Fit on 6; validate on independent remaining samples. Small groups read all.
        candidates=list(items);rng.shuffle(candidates)
        sample=candidates[:min(12,len(candidates))]
        records=[]
        try:
            for f,r in sample:
                with rasterio.open(f) as ds:
                    if ds.crs is None or ds.crs.to_epsg()!=epsg:raise ValueError("Header CRS disagrees with filename")
                    records.append((r,ds.transform,ds.width,ds.height))
            if len(items)<=12:
                transforms={r["source_path"]:(t,w,h) for r,t,w,h in records}
                mode="header"
            else:
                train=records[:6];test=records[6:]
                X=np.array([[1,r["ti"],r["tj"]] for r,t,w,h in train],float)
                if np.linalg.matrix_rank(X)<3:raise ValueError("Insufficient independent tile indices")
                Y=np.array([[t.c,t.f] for r,t,w,h in train])
                coef=np.linalg.lstsq(X,Y,rcond=None)[0]
                t0=records[0][1];w0,h0=records[0][2:]
                from affine import Affine
                def inferred(r):
                    x,y=np.array([1,r["ti"],r["tj"]])@coef
                    return Affine(t0.a,t0.b,x,t0.d,t0.e,y),w0,h0
                for r,t,w,h in records:
                    pred,pw,ph=inferred(r)
                    if (w,h)!=(pw,ph) or not np.allclose(list(t)[:6],list(pred)[:6],rtol=0,atol=.01):
                        raise ValueError("Tile transform calibration failed")
                transforms={r["source_path"]:inferred(r) for f,r in items}
                mode="calibrated_filename"
            for f,r in items:
                t,w,h=transforms[r["source_path"]]
                corners=[(0,0),(w,0),(w,h),(0,h),(0,0)]
                xy=[]
                for (x0,y0),(x1,y1) in zip(corners,corners[1:]):
                    xy.extend(t*(x0+z*(x1-x0),y0+z*(y1-y0)) for z in np.linspace(0,1,8,endpoint=False))
                xy.append(xy[0])
                lon,lat=transform(f"EPSG:{epsg}","EPSG:4326",[x for x,y in xy],[y for x,y in xy])
                r["footprint_json"]=json.dumps({"type":"Polygon","coordinates":[list(zip(lon,lat))]},separators=(",",":"))
                r["geometry_method"]=mode
            print(year,epsg,len(items),"files,",len(records),"headers,",mode,flush=True)
        except Exception as e:
            for f,r in items:r["error"]=str(e)
            print(year,epsg,"UNRESOLVED:",e,flush=True)
    fields=["source_path","reference_year","filename","bytes","epsg","ti","tj","date","geometry_method","footprint_json","error"]
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp")
    with tmp.open("w",newline="") as out:
        w=csv.DictWriter(out,fieldnames=fields);w.writeheader();w.writerows(rows)
    tmp.replace(a.output)
    print("Catalogue:",a.output,"files:",len(rows),"GB:",sum(r["bytes"] for r in rows)/1e9,"unresolved:",sum(bool(r.get("error")) for r in rows))
if __name__=="__main__":main()
