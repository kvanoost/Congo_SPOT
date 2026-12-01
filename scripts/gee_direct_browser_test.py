#!/usr/bin/env python3
"""One-file, browser-assisted direct Earth Engine upload test (no GCS API).
Uses only the documented Code Editor UI. Human signs in and approves upload.
No credentials, cookies or browser network logs are extracted by this script.
"""
import argparse
from pathlib import Path
import re
import sys

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("/Volumes/LaCie/From_Patrick/ssa_samples_v2"))
    parser.add_argument("--file",type=Path,help="Explicit source TIFF on LaCie")
    parser.add_argument("--profile",type=Path,default=Path.home()/".congo_spot_browser")
    parser.add_argument("--open-browser",action="store_true",help="Enable browser-assisted file selection; otherwise inventory only")
    args=parser.parse_args()
    root=args.root.resolve()
    if args.file:
        source=args.file.resolve()
    else:
        directory=root/"2022"/"32632"
        candidates=sorted(p for p in directory.glob("*.tif") if p.is_file() and not p.name.startswith("."))
        if not candidates:raise SystemExit("No pilot originals found; supply --file.")
        source=candidates[0].resolve()
    if not source.is_file() or source.suffix.lower() not in (".tif",".tiff") or not source.is_relative_to(root):
        raise SystemExit("Choose an existing TIFF within the original archive.")
    if source.stat().st_size>10_000_000_000:raise SystemExit("File exceeds 10 GB UI limit.")
    ident="SPOT_direct_test_"+source.stem
    if not re.fullmatch(r"[A-Za-z0-9_-]+",ident):raise SystemExit("Unexpected filename")
    asset="projects/tropsedslu/assets/"+ident
    print("Source:",source)
    print("Bytes:",source.stat().st_size)
    print("Destination:",asset)
    print("No GCS staging; no source copies; no overwrite.")
    if not args.open_browser:return
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
    args.profile.mkdir(mode=0o700,parents=True,exist_ok=True)
    with sync_playwright() as pw:
        # Dedicated profile, not the user's normal browser profile.
        context=pw.chromium.launch_persistent_context(str(args.profile),channel="chrome",headless=False)
        try:
            page=context.pages[0] if context.pages else context.new_page()
            page.goto("https://code.earthengine.google.com/",wait_until="domcontentloaded",timeout=120_000)
            print("\nIn Chrome, sign in normally and select tropsedslu.")
            print("Assets > NEW > Image upload (GeoTIFF). Do NOT click SELECT yet.")
            input("When the upload dialog is open, press Enter here in Terminal: ")
            print("Now click SELECT in the Earth Engine upload dialog within two minutes.")
            try:
                with page.expect_file_chooser(timeout=120_000) as event:
                    pass  # The user clicks SELECT in the visible browser.
                event.value.set_files(str(source))
            except PlaywrightTimeout:
                print("File chooser not detected. Select the printed source manually instead.")
            print("\nCheck the selected file and set the asset ID to:")
            print(asset)
            print("If the UI already supplies projects/tropsedslu/assets/, enter only:")
            print(ident)
            print("Keep existing nodata/mask semantics; do not set zero as nodata.")
            print("Use MEAN pyramiding for RGB, if the dialog offers it.")
            print("Click UPLOAD yourself only after checking the project and destination.")
            print("Keep browser open until upload is complete and ingestion task appears.")
            print("Inspect Tasks for success or failure. No automatic retries or new uploads.")
            input("Press Enter only when you are ready to close the test browser: ")
        finally:
            context.close()
if __name__=="__main__":
    main()
