#!/usr/bin/env python3
"""Stage original TIFFs from LaCie into native EE assets, bounded and restartable."""
import argparse, json, sqlite3, time, re, hashlib, base64
from pathlib import Path
from datetime import datetime
import ee, google.auth, rasterio
from google.cloud import storage
from google.api_core.exceptions import NotFound

P="tropsedslu"; ROOT=f"projects/{P}/assets"; COLL=ROOT+"/SPOT"
BUCKET="uclouvain-congo-spot-stage-us"; PREFIX="staging/spot_native_v1/"
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=Path,default=Path("/Volumes/LaCie/From_Patrick/ssa_samples_v2"))
    ap.add_argument("--target-gb",type=float,default=100)
    ap.add_argument("--stage-gb",type=float,default=5)
    ap.add_argument("--parallel",type=int,default=5)
    ap.add_argument("--execute",action="store_true")
    ap.add_argument("--state",type=Path,default=Path.home()/".congo_spot_ingestion_us.sqlite")
    ap.add_argument("--reference-priority",action="store_true",help="Only the 12 reference-overlap footprints, in ranked order")
    a=ap.parse_args()
    assert 0<a.target_gb<=100 and 0<a.stage_gb<=5 and 1<=a.parallel<=5
    files=sorted(p for p in a.root.rglob("*.tif") if not p.name.startswith(".") and p.relative_to(a.root).parts[0] in ("2018","2022"))
    if not files:raise RuntimeError("No originals found")
    # Match zone and signed indices in BOTH UTM hemispheres. Patrick's
    # tiles may use a northern UTM CRS even south of the equator.
    priority=[(35,29,-50),(35,37,-42),(33,37,-58),(35,41,-50),(35,29,-38),(35,-35,10),(33,25,-62),(34,-3,-6),(35,-19,-54),(34,-47,78),(35,33,-46),(35,41,-30)]
    if a.reference_priority:
        selected={k:[] for k in priority}
        for p in files:
            m=re.fullmatch(r"ssa_samples_v2_tile_(32[67]\d{2})_(-?\d+)_(-?\d+)_(\d{8})",p.stem)
            if m:
                epsg,ti,tj=map(int,m.groups()[:3])
                k=(epsg%100,ti,tj)
                if k in selected:selected[k].append(p)
        files=[p for k in priority for p in selected[k]]
        for k in priority:
            print("Priority zone/ti/tj",k,"acquisitions:",len(selected[k]),flush=True)
            for p in selected[k]:
                print("  ",p.relative_to(a.root).as_posix(),flush=True)
        if not files:raise RuntimeError("No matching original TIFFs")
    # Interleave year/UTM groups for coverage; deterministic plan across restarts.
    groups={}
    for p in files:groups.setdefault(p.relative_to(a.root).parts[:2],[]).append(p)
    from collections import deque
    groups={k:deque(v) for k,v in sorted(groups.items())} if not a.reference_priority else {"priority":deque(files)}
    plan=[];total=0
    while any(groups.values()):
        for q in groups.values():
            if not q:continue
            p=q.popleft();size=p.stat().st_size
            if total+size>a.target_gb*1e9:continue
            rel=p.relative_to(a.root).as_posix()
            ident=rel.replace("/","_").removesuffix(".tif")
            assert re.fullmatch(r"[A-Za-z0-9_-]+",ident)
            plan.append((p,rel,COLL+"/"+ident,size));total+=size
        if total>=a.target_gb*1e9:break
    print(f"Plan: {len(plan)} tiles, {total/1e9:.3f} GB originals. No Mac copies.")
    if a.reference_priority:
        for p,rel,asset,size in plan:print(rel,round(size/1e6,2),"MB")
    if not a.execute:return
    creds,_=google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    ee.Initialize(credentials=creds.with_quota_project(P),project=P)
    client=storage.Client(project="congo-imagery-archive",credentials=creds)
    bucket=client.bucket(BUCKET);bucket.reload()
    assert bucket.location.lower()=="us-central1" and bucket.storage_class=="STANDARD"
    assert bucket.iam_configuration.public_access_prevention=="enforced"
    assert bucket.iam_configuration.uniform_bucket_level_access_enabled
    assert not bucket.versioning_enabled and not bucket.retention_period
    assert not bucket.soft_delete_policy.retention_duration_seconds
    print("Private US staging bucket verified",flush=True)
    def get(path):
        try:return ee.data.getAsset(path)
        except ee.EEException as ex:
            msg=str(ex).lower()
            # EE returns an ambiguous 404 for absent or inaccessible assets.
            # Only proceed to create when the exact parent listing confirms absence.
            if ("not found" in msg or "does not exist" in msg) and "permission" not in msg:
                parent=path.rsplit("/",1)[0]
                params={"parent":parent,"pageSize":1000}
                while True:
                    page=ee.data.listAssets(params)
                    if any((x.get("name") or x.get("id"))==path for x in page.get("assets",[])):
                        raise RuntimeError("Asset exists but cannot be read: "+path) from ex
                    token=page.get("nextPageToken")
                    if not token:return None
                    params["pageToken"]=token
            raise
    if get(COLL) is None:ee.data.createAsset({"type":"IMAGE_COLLECTION"},COLL)
    else:assert get(COLL)["type"]=="IMAGE_COLLECTION"
    db=sqlite3.connect(a.state)
    db.execute("create table if not exists jobs (asset text primary key, source text, generation integer, operation text, status text)")
    db.commit()
    def save(asset,source,generation,operation,status):
        db.execute("insert or replace into jobs values (?,?,?,?,?)",(asset,source,generation,operation,status));db.commit()
    def quota():
        q=ee.data.getAssetRootQuota(ROOT)
        return int(q["asset_size"]["limit"])-int(q["asset_size"]["usage"])
    def validate(asset,p,rel):
        info=get(asset)
        if info is None:raise RuntimeError("Completed asset missing")
        if info.get("properties",{}).get("source_path")!=rel:raise RuntimeError("Provenance mismatch")
        with rasterio.open(p) as src:
            import numpy as np, requests
            from affine import Affine
            from rasterio.windows import Window
            from rasterio.io import MemoryFile
            img=ee.Image(asset)
            pj=img.select("R").projection().getInfo()
            assert pj["crs"]==src.crs.to_string() and Affine(*pj["transform"]).almost_equals(src.transform)
            for x,y in [(0,0),(.5,.5),(1,1)]:
                w=Window(int(x*(src.width-16)),int(y*(src.height-16)),16,16)
                expected=src.read(window=w);mask=src.read_masks(window=w)>0
                t=src.window_transform(w)
                combined=img.unmask(0,False).toUint8().addBands(img.mask().rename(["mR","mG","mB"]).unmask(0,False).toUint8())
                url=combined.getDownloadURL({"bands":["R","G","B","mR","mG","mB"],"crs":src.crs.to_string(),"crs_transform":list(t)[:6],"dimensions":[16,16],"format":"GEO_TIFF","filePerBand":False})
                res=requests.get(url,timeout=90);res.raise_for_status()
                with MemoryFile(res.content) as mem,mem.open() as ds:
                    assert ds.shape==(16,16) and ds.count==6 and ds.transform.almost_equals(t)
                    got=ds.read()
                assert np.array_equal(got[3:]>0,mask) and np.array_equal(got[:3][mask],expected[mask])
        return info
    def finish(p,rel,asset,gen,op):
        # Only delete this exact staging generation after successful sampled validation.
        info=validate(asset,p,rel)
        b=bucket.blob(PREFIX+rel,generation=gen)
        try:b.delete(if_generation_match=gen)
        except NotFound:pass
        save(asset,rel,gen,op,"verified")
        print("Verified",rel,"EE bytes",info.get("sizeBytes"),"free GiB",round(quota()/2**30,2),flush=True)
    pending={}
    # Resume recorded operations; unknown submission outcome stops, not resubmits.
    for asset,rel,gen,op,status in db.execute("select * from jobs where status!='verified'").fetchall():
        if status=="submitting":raise RuntimeError("Uncertain submission: "+asset+"; inspect EE tasks before recovery")
        if status!="active":raise RuntimeError("Unresolved failed job: "+asset)
        pending[asset]=(a.root/rel,rel,gen,op)
    def drain():
        for asset,(p,rel,gen,op) in list(pending.items()):
            result=ee.data.getOperation(op)
            if not result.get("done"):continue
            if result.get("error"):raise RuntimeError(str(result["error"])+"; staging retained")
            finish(p,rel,asset,gen,op);del pending[asset]
    for p,rel,asset,size in plan:
        drain()
        old=db.execute("select status from jobs where asset=?",(asset,)).fetchone()
        if old:
            if old[0]=="verified" and get(asset) is None:raise RuntimeError("Previously verified asset missing: "+asset)
            continue
        if get(asset) is not None:raise RuntimeError("Existing untracked asset: "+asset)
        while len(pending)>=(1 if not db.execute("select 1 from jobs where status='verified'").fetchone() else a.parallel):
            time.sleep(20);drain()
        # Guard with substantial free reserve and conservative per-batch allowance.
        if quota()<25*2**30+4*sum(x[0].stat().st_size for x in pending.values())+4*size:
            print("Stopping before quota reserve is breached.");break
        stage=sum(int(b.size or 0) for b in client.list_blobs(BUCKET))
        if stage+size>a.stage_gb*1e9:raise RuntimeError("Staging allowance reached; inspect retained objects")
        with rasterio.open(p) as src:
            assert src.count==3 and src.dtypes==("uint8",)*3 and min(src.shape)>=16
            assert src.crs and all(abs(x-1.5)<1e-6 for x in src.res)
        date=datetime.strptime(p.stem.rsplit("_",1)[-1],"%Y%m%d")
        b=bucket.blob(PREFIX+rel)
        h=hashlib.md5()
        with p.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
        md5=base64.b64encode(h.digest()).decode()
        if b.exists():b.reload()
        else:b.upload_from_filename(str(p),if_generation_match=0,checksum="md5",content_type="image/tiff")
        b.reload();assert b.md5_hash==md5 and int(b.size)==size
        gen=int(b.generation)
        manifest={"name":asset,"tilesets":[{"id":"ts","sources":[{"uris":[f"gs://{BUCKET}/{PREFIX}{rel}"]}]}],
          "bands":[{"id":x,"tilesetId":"ts","tilesetBandIndex":i,"pyramidingPolicy":"MEAN"} for i,x in enumerate(["R","G","B"])],
          "startTime":date.strftime("%Y-%m-%dT00:00:00Z"),
          "properties":{"source_path":rel,"source_md5":md5,"reference_year":int(rel.split("/")[0]),"band_identity":"provisional_RGB"}}
        save(asset,rel,gen,"","submitting")
        result=ee.data.startIngestion(ee.data.newTaskId()[0],manifest,allow_overwrite=False)
        op=result.get("name")
        if not op:raise RuntimeError("Missing operation name: "+str(result))
        save(asset,rel,gen,op,"active");pending[asset]=(p,rel,gen,op)
        print("Submitted",rel,op,flush=True)
    while pending:time.sleep(20);drain()
    print("Finished; verified jobs:",db.execute("select count(*) from jobs where status='verified'").fetchone()[0])
if __name__=="__main__":main()
