# Local Windows historical imagery pilot

No Google login, Colab or Drive connection is used. This is metadata-only; it never invokes imagery download. Provider permission and institutional IT policies still apply. Do not enable provider requests until authorized.

## Windows PowerShell

1. Download Python from https://www.python.org/downloads/windows/ (or use existing Python).
2. Download and extract the Windows x64 release from https://github.com/Mbucari/GEHistoricalImagery/releases/tag/v0.7.1 . Locate the actual executable in the extracted folder.
3. Save local_historical_availability.py into a folder, e.g. C:\Congo_SPOT. Copy G2001.kml and optionally site_reference_observations.csv into that folder using an approved transfer method. Do not commit reference data to GitHub.
4. Open PowerShell in that folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install pandas geopandas
.\.venv\Scripts\python.exe .\local_historical_availability.py --exe "C:\path\to\extracted\GEHistoricalImagery.exe" --roi .\G2001.kml --reference .\site_reference_observations.csv
```

Replace the example executable path with its actual path. Omit --reference if you only want the imagery inventory. The command above does not query the provider unless a local cached inventory already exists. Once metadata access is authorized, append --authorized-metadata to run the query. Default provider is TM (Google Earth), zoom 18; use --provider Wayback or --provider both if separately authorized. Use a separate --out folder per circle. Successful inventory files are reused; --refresh explicitly reruns. 

Results: raw GeoJSON, logs, date_inventory.csv and (if reference supplied) ranked_dates.csv and proposed_plan.json. Footprints are metadata-derived, not verified usable raster coverage. The trajectory ranking uses previously processed G2001 Wayback dates as nominal anchors and is intended for G2001; adapt the anchor list for other sites. Same-month labels are not exact-day observations. 

The native Windows executable and script have not been tested on the office PC. If the help or availability call fails, share the error log without credentials. No automatic retries or downloads are implemented.
