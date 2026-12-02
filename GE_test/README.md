# Historical imagery — numbered workflow

All outputs stay in Google Drive `Colab Notebooks/Congo_SPOT/GE_test/`. PanAfrica GitHub, Drive and production GEE/GCS assets are read-only. Never train or retrieve provider imagery without documented rights. Old pilot notebooks are preserved verbatim in `legacy/`; existing prediction caches are unchanged.

| Notebook | Runtime | Purpose |
|---|---|---|
| [NB00 Circle priorization](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB00_Circle_priorization.ipynb) | CPU | Rank original circles using trajectories and ecological strata; run once |
| [NB01 Archive QC](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB01_Archive_QC.ipynb) | CPU | Check archived GeoTIFFs and actual coverage |
| [NB02 Rufin inference](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB02_Rufin_inference.ipynb) | GPU | Registration and frozen pretrained model predictions |
| [NB03 PanAfrica inference](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB03_PanAfrica_inference.ipynb) | CPU | Frozen annual and May/monthly state, parity checks |
| [NB04 Multisite comparison](https://colab.research.google.com/github/kvanoost/Congo_SPOT/blob/main/GE_test/NB04_Multisite_comparison.ipynb) | CPU | Cached area, agreement, state and trajectory evaluation |

Run NB00, then acquire authorized imagery circle by circle using Windows, then NB01–04. Set SITES=['G1001'] for the first new-site run. NB04 can subsequently use ['G2001','G1001']. New notebooks require Colab runtime verification; original pilots remain available as fallback. NB02 uses content-keyed registration/inference caches and may need high RAM for a large image stack. NB03/04 require explicit STACK_OVERRIDES if multiple prediction stacks contain the same date. Legacy G2001 Wayback predictions are discovered from their existing folder. No production changes. Ecological strata are proxies for agricultural systems.

Windows active scripts in `windows/`; original root paths are retained for existing PowerShell download commands. The old buffer/archive helpers are retained for backwards compatibility. 

Future NB05: Rufin adaptation with leave-one-circle-out validation, starting with extent threshold calibration and lightweight object filtering, then sparse-label fine-tuning only if justified. Keep frozen original predictions untouched. Five circles permit exploratory site-held-out testing, not strong generalization claims.
