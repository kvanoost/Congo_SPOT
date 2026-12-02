# Historical imagery — QC-first workflow

All outputs stay in Google Drive `Colab Notebooks/Congo_SPOT/GE_test/`. PanAfrica GitHub, Drive and production GEE/GCS assets are read-only. Only acquire/use imagery with documented provider rights, including external ML use. Existing pilot notebooks in `legacy/`, frozen model predictions and original baseline results are preserved.

## Execution order

| Notebook | Runtime | Purpose |
|---|---|---|
| [NB00 Circle priorization](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB00_Circle_priorization.ipynb) | CPU | Rank circles, prepare reference observations; run once |
| [NB01 Archive QC](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB01_Archive_QC.ipynb) | CPU | Archive integrity, resumable manual RGB review, two-stage raw cloud masks, optional registered-mask repair |
| [NB02 Rufin inference](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB02_Rufin_inference.ipynb) | GPU | QC-gated registration and frozen inference; align cloud masks without changing input RGB |
| [NB03 PanAfrica inference](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB03_PanAfrica_inference.ipynb) | CPU | Frozen annual and May/monthly state, parity checks; retained dates only |
| [NB04 Multisite comparison](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB04_Multisite_comparison.ipynb) | CPU | Common-support state, native points and trajectory evaluation |
| [NB04B Spatial turnover](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB04B_Spatial_turnover.ipynb) | CPU | Gross gain/loss and net change on common clear support |
| [NB05 Rufin diagnostics](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB05_Rufin_calibration.ipynb) | CPU | Threshold, seasonality, held-out calibration and short-interval diagnostics |
| [NB06 Report figures](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB06_Report_figures.ipynb) | CPU | Real RGB, QC predictions and reference-observation panels |
| NB07 (planned) | GPU | Fine-tuning; not implemented |

## Quality-control contract

No migration or repeated manual review is required. NB01 now writes to the original authoritative location so all existing decisions survive.

- `multisite_comparison/NB05/manual_image_quality.csv`: site/date/provider flags; select earlier images to correct decisions.
- `multisite_comparison/NB05/cloud_masks_raw/`: new nominal-grid two-stage candidate masks, source SHA256 recorded.
- `multisite_comparison/NB05/cloud_masks/`: registered prediction-grid masks, including existing pilot masks. Values: 0 clear, 1 cloud, 255 unavailable.
- NB01 Section 5 is optional CPU-only repair for specific already registered acquisitions. This can repair legacy Wayback masks without recovering source GeoTIFFs or running GPU inference.
- NB02 applies the recorded moving-to-reference translation to raw masks; it does not black out RGB before model inference. Legacy registration references may be retained for alignment even if their observation is excluded.
- Inspect candidates visually; set `APPROVE_CANDIDATE_MASKS=True` in NB02–04B only after approval. Empty, missing, stale or fully obscured masks cause exclusion; missing/unreviewed/uncertain/rejected acquisitions are excluded. Grid or format inconsistencies fail loudly.
- NB04 and NB04B preserve original results and write QC results under `multisite_comparison_QC/` and each site's `panafrica_comparison/metrics_QC/`. The audit includes mask paths, SHA256 and exclusion reasons.
- NB05 and NB06 read QC results by default; `USE_QC=False` selects original diagnostics. Original imagery may still appear in diagnostic RGB panels. Report panels are display-resolution only.
- Original-vs-QC spatial comparisons can differ in valid area or interval duration; they are not causal or matched-pixel estimates. Reference samples do not establish independent PanAfrica validation where training membership is unknown.

## Running new circles

Acquire authorized imagery using Windows and archive it in `Historical_archive/<site>/imagery/<provider>/YYYY-MM-DD.tif` with original and buffered KMLs under `inputs/`. Set SITES consistently in all notebooks. Run NB01; review new acquisitions and inspect cloud candidates. Then run NB02–04B, followed by diagnostics and reporting. NB02 retains indexed cached predictions even for excluded dates, but NB03–04B filter them in QC mode. Existing G2001 legacy stack overrides remain explicit; do not mix reference frames.

For the three completed pilot circles, reuse all existing RGB decisions, masks, and predictions. Run NB04 and NB04B directly (approval flag enabled) if the saved candidates have already been inspected; then NB05 and NB06. No new GPU work or remote inference is needed. NB01 can be reopened later for repairs. New upstream raw masks must be aligned through NB02 before evaluation; an already registered repair does not require NB02.

Windows active scripts in `windows/`; original root paths retained for existing PowerShell download commands. New code changes require Colab runtime verification; old pilot data remain available. Historical provider RGB-only cloud detection is imperfect (especially haze, shadows, bright soil). Ecological strata are proxies for agricultural systems. NB07 is deliberately deferred until the QC baseline is established.
