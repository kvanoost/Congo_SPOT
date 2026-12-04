# Historical imagery V2
Branch historical_v2. Existing archive and old notebooks remain unchanged. V2 derived outputs only in MyDrive/Colab Notebooks/Congo_SPOT/GE_test/v2.
## Run order
- NB00: CPU, freeze existing QC and audit annotation sources; review annotation_review.csv. G2005 2023-08-05 explicitly low interpretability per user; other dates unreviewed, preview only.
- NB01: CPU, original zero-shot baseline using existing predictions, points and polygons; paired common support with PanAfrica A/B/C; fractional state and gain/loss/net/gross at 15/30/60/120/500m. PanAfrica point overlap is not independent validation. No new GPU/GEE inference.
- NB02 planned: frozen S2/HLS RG correction, hybrid, TTA fallback; reuse evaluation support.
- NB03 planned: production after transfer assessment.
Legacy experiments are retained, not rerun. No deletion until reproducibility established. First implementation reuses NB04 code for parity; utility extraction and corrected inference integration follow baseline verification.
