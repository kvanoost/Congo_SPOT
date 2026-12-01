#!/usr/bin/env python3
"""Local-only benchmark or bounded, resumable COG upload. Never edits source files."""
import argparse, base64, hashlib, json, shutil, tempfile, time
from pathlib import Path
import numpy as np
import rasterio
from rasterio.shutil import copy
from rasterio.warp import transform_bounds

PROJECT="congo-imagery-archive"
BUCKET="uclouvain-congo-imagery"
PILOT="ssa_samples_v2/2022/32632/"
CATALOG="catalogue/archive_v1.json"
GIB=2**30
RECIPES={
    "baseline":dict(COMPRESS="DEFLATE",LEVEL=6,BLOCKSIZE=256,PREDICTOR="NO"),
    "deflate6":dict(COMPRESS="DEFLATE",LEVEL=6,BLOCKSIZE=256,PREDICTOR="STANDARD"),
    "deflate9":dict(COMPRESS="DEFLATE",LEVEL=9,BLOCKSIZE=256,PREDICTOR="STANDARD"),
    "zstd9":dict(COMPRESS="ZSTD",LEVEL=9,BLOCKSIZE=256,PREDICTOR="STANDARD"),
    "zstd15":dict(COMPRESS="ZSTD",LEVEL=15,BLOCKSIZE=256,PREDICTOR="STANDARD"),
    "zstd9_512":dict(COMPRESS="ZSTD",LEVEL=9,BLOCKSIZE=512,PREDICTOR="STANDARD"),
    "deflate6_512":dict(COMPRESS="DEFLATE",LEVEL=6,BLOCKSIZE=512,PREDICTOR="STANDARD"),
}
def digest(path, kind):
    h=hashlib.new(kind)
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h
def convert(src,dst,recipe):
    opts=RECIPES[recipe]
    copy(str(src),str(dst),driver="COG",**opts,
         OVERVIEWS="IGNORE_EXISTING",OVERVIEW_RESAMPLING="AVERAGE",
         NUM_THREADS="4",BIGTIFF="IF_SAFER")
    with rasterio.open(src) as a,rasterio.open(dst) as b:
        assert (a.crs,a.transform,a.shape,a.count,a.dtypes)==(b.crs,b.transform,b.shape,b.count,b.dtypes)
        assert np.array_equal(a.nodatavals,b.nodatavals,equal_nan=True) if all(x is not None for x in a.nodatavals+b.nodatavals) else a.nodatavals==b.nodatavals
        assert b.tags(ns="IMAGE_STRUCTURE").get("LAYOUT")=="COG"
        assert all(x==(opts["BLOCKSIZE"],)*2 for x in b.block_shapes)
        assert b.overviews(1) or max(b.shape)<=opts["BLOCKSIZE"]
        # Window-wise exact validation; bounded RAM.
        for _,w in b.block_windows(1):
            assert np.array_equal(a.read(window=w),b.read(window=w),equal_nan=True)
            assert np.array_equal(a.read_masks(window=w),b.read_masks(window=w))
def inventory(root):
    files=sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith(".") and p.suffix.lower()==".tif" and p.relative_to(root).parts[0] in ("2018","2022"))
    if not files:raise RuntimeError("No TIFFs found under 2018 or 2022")
    return files
def key(root,p):return "ssa_samples_v2/"+p.relative_to(root).as_posix()
def record(p,name,blob):
    with rasterio.open(p) as s:
        if s.crs is None:raise ValueError("Missing CRS")
        return dict(name=name,bounds_wgs84=list(transform_bounds(s.crs,"EPSG:4326",*s.bounds)),
                    crs=str(s.crs),transform=list(s.transform)[:6],width=s.width,height=s.height,
                    bands=s.count,resolution=list(s.res),dtype=s.dtypes[0],
                    acquisition_date=p.stem.rsplit("_",1)[-1],
                    reference_year=name.split("/")[1],size_bytes=int(blob.size),generation=str(blob.generation))
def space(work,p):
    with rasterio.open(p) as s:
        decoded=s.width*s.height*sum(np.dtype(t).itemsize for t in s.dtypes)
    required=20*GIB+max(2*GIB,5*decoded,5*p.stat().st_size)
    if shutil.disk_usage(work).free<required:raise RuntimeError("Insufficient scratch space; preserving at least 20 GiB headroom.")
def benchmark(args,files,work):
    # Stratified by directory order (year/UTM); no cloud connection.
    indices=np.linspace(0,len(files)-1,min(args.samples,len(files)),dtype=int)
    stats={k:[0,0,0] for k in RECIPES}
    for i in indices:
        p=files[i];space(work,p)
        for recipe in RECIPES:
            with tempfile.TemporaryDirectory(dir=work,prefix="bench-") as d:
                dst=Path(d)/"image.tif";t=time.monotonic()
                convert(p,dst,recipe)
                stats[recipe][0]+=p.stat().st_size;stats[recipe][1]+=dst.stat().st_size;stats[recipe][2]+=time.monotonic()-t
                print(p.name,recipe,round(dst.stat().st_size/1e6,2),"MB",flush=True)
    print("\nrecipe,original_MB,cog_MB,reduction_pct,seconds")
    for k,(a,b,t) in sorted(stats.items(),key=lambda x:x[1][1]):
        print(f"{k},{a/1e6:.2f},{b/1e6:.2f},{100*(1-b/a):.2f},{t:.1f}")
def upload(args,files,work):
    from google.cloud import storage
    from google.api_core.exceptions import NotFound
    client=storage.Client(project=PROJECT)
    bucket=client.bucket(BUCKET);bucket.reload()
    if bucket.location.lower()!="europe-west1" or bucket.storage_class!="STANDARD":raise RuntimeError("Unexpected bucket configuration")
    if not bucket.iam_configuration.uniform_bucket_level_access_enabled or bucket.iam_configuration.public_access_prevention!="enforced":
        raise RuntimeError("Require uniform access and enforced public access prevention")
    remote={b.name:b for b in client.list_blobs(BUCKET)}
    total=sum(int(b.size or 0) for b in remote.values())
    print("Existing bucket GiB:",round(total/GIB,3))
    # Preserve pilot objects; verify inventory against previously built private catalogue.
    pilot_blob=remote.get("catalogue/pilot_2022_32632.json")
    pilot_names={k for k in remote if k.startswith(PILOT) and k.lower().endswith(".tif")}
    accepted=set()
    if pilot_names:
        if not pilot_blob or not args.accept_existing_pilot:raise RuntimeError("Existing pilot requires catalogue and --accept-existing-pilot (previously verified pilot only).")
        accepted={r["name"] for r in json.loads(pilot_blob.download_as_bytes())["images"]}
        if accepted!=pilot_names or len(accepted)!=60:raise RuntimeError("Pilot inventory mismatch")
    records=[];new=0;added=0
    # Rebuild catalogue from all currently present, validated objects matching local source.
    # Never overwrite existing imagery; unknown objects stop the run.
    bykey={key(args.root,p):p for p in files}
    existing={k:b for k,b in remote.items() if k.startswith("ssa_samples_v2/") and k.lower().endswith(".tif")}
    if set(existing)-set(bykey):raise RuntimeError("Cloud contains TIFFs absent from source inventory")
    for name,b in existing.items():
        p=bykey[name]
        if name not in accepted:
            md=b.metadata or {}
            if not b.md5_hash or md.get("cog_md5")!=b.md5_hash or not md.get("source_sha256"):
                raise RuntimeError("Unverified existing object: "+name)
            stat=p.stat()
            quick_match=(md.get("source_size")==str(stat.st_size) and md.get("source_mtime_ns")==str(stat.st_mtime_ns))
            # The source drive is read-only. Avoid rehashing hundreds of GB on every restart.
            # Older uploads or changed source metadata require a fresh SHA-256 comparison.
            if args.verify_existing_source or not quick_match:
                if md["source_sha256"]!=digest(p,"sha256").hexdigest():
                    raise RuntimeError("Existing source changed: "+name)
        records.append(record(p,name,b))
    # Save private catalogue with generation precondition; no silent concurrent overwrite.
    old=remote.get(CATALOG)
    generation=int(old.generation) if old else 0
    def publish():
        nonlocal generation
        payload=json.dumps({"version":1,"prefix":"ssa_samples_v2/","images":sorted(records,key=lambda r:r["name"])},separators=(",",":"))
        blob=bucket.blob(CATALOG)
        blob.upload_from_string(payload,content_type="application/json",if_generation_match=generation,checksum="md5")
        generation=int(blob.generation)
        print("Catalogue published:",len(records),"images",flush=True)
    for p in files:
        name=key(args.root,p)
        if name in existing:continue
        if new>=args.max_new_files or added>=args.max_upload_gib*GIB:break
        space(work,p)
        with tempfile.TemporaryDirectory(dir=work,prefix="upload-") as d:
            dst=Path(d)/"image.tif"
            convert(p,dst,args.recipe)
            size=dst.stat().st_size
            if added+size>args.max_upload_gib*GIB or total+size>args.max_total_gib*GIB:
                print("Upload byte allowance reached; stopping before upload.");break
            md5=base64.b64encode(digest(dst,"md5").digest()).decode()
            blob=bucket.blob(name)
            stat=p.stat()
            blob.metadata={"source_sha256":digest(p,"sha256").hexdigest(),"source_size":str(stat.st_size),"source_mtime_ns":str(stat.st_mtime_ns),"cog_md5":md5,"recipe":args.recipe}
            blob.upload_from_filename(str(dst),content_type="image/tiff",if_generation_match=0,checksum="md5",timeout=120)
            blob.reload()
            if blob.md5_hash!=md5 or int(blob.size)!=size:raise RuntimeError("Cloud integrity check failed: "+name)
            records.append(record(p,name,blob))
            new+=1;added+=size;total+=size
            print(f"Verified {new}: {name} | {size/1e6:.1f} MB | session {added/GIB:.2f} GiB",flush=True)
        if new%25==0:publish()
    publish()
    print(f"New verified: {new}; uploaded {added/GIB:.3f} GiB; catalogue {len(records)}/{len(files)} TIFFs.")
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["benchmark","upload"])
    parser.add_argument("--root",type=Path,default=Path("/Volumes/LaCie/From_Patrick/ssa_samples_v2"))
    parser.add_argument("--work",type=Path,default=Path.home()/".congo_spot_scratch")
    parser.add_argument("--samples",type=int,default=10)
    parser.add_argument("--recipe",choices=RECIPES,default="deflate6")
    parser.add_argument("--max-new-files",type=int,default=100)
    parser.add_argument("--max-upload-gib",type=float,default=10)
    parser.add_argument("--max-total-gib",type=float,default=500)
    parser.add_argument("--accept-existing-pilot",action="store_true")
    parser.add_argument("--verify-existing-source",action="store_true",help="Rehash all previously uploaded non-pilot source files, instead of checking size and mtime")
    args=parser.parse_args()
    args.root=args.root.resolve();args.work=args.work.resolve()
    if args.work==args.root or args.root in args.work.parents:raise ValueError("Scratch must be outside source")
    if min(args.samples,args.max_new_files,args.max_upload_gib,args.max_total_gib)<=0:raise ValueError("Limits must be positive")
    args.work.mkdir(parents=True,exist_ok=True)
    files=inventory(args.root)
    print("Source TIFFs:",len(files),"scratch:",args.work,flush=True)
    if args.mode=="benchmark":benchmark(args,files,args.work)
    else:upload(args,files,args.work)
if __name__=="__main__":main()
