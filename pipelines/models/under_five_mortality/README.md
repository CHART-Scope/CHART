# MP under-five mortality model

Review-only integration of the modeller's Madhya Pradesh under-five hand-over,
version 2 (22 October 2026), which replaces the August 2026 division-only
analysis. v2 fits one MP-wide curve per age group (NFHS-5 2019-21, deaths since
1 January 2000; time-stratified case-crossover, daily Tmax lags 0-3) and
division BLUP curves for neonatal and under-5.

CHART packages the state under-5 curve only. The v2 guide recommends the state
curve over the division curves, so Madhya Pradesh has its own observed figure
and divisions and districts inherit the state curve, each scored on its own
temperatures. The reference is the state's 1991-2020 mean daily Tmax (the mean
of the districts' `ref_tmax_1991_2020`). The under-5 age group is exploratory
(approximate death dates) and no age group is statistically significant.

The compact artifact contains the basis definition, coefficients, covariance,
reference, support limits and aggregate counts only. The hand-over files stay
outside Git. Rebuild the artifact from the zip's `model_files/` folder; the
script refuses to write it unless the basis reproduces the hand-over's
`validation_cases_u5.csv` within 1e-3:

```bash
Rscript pipelines/models/under_five_mortality/inference/package_mp_model_v2.R \
  /path/to/model_files \
  pipelines/models/under_five_mortality/model/IN_MP_under5_mortality_tmax_v0.2.0-review.rds
Rscript pipelines/models/under_five_mortality/tests/test_compact_model.R \
  pipelines/models/under_five_mortality/model/IN_MP_under5_mortality_tmax_v0.2.0-review.rds \
  /path/to/model_files/validation_cases_u5.csv
```

Upload the artifact to the release's `base_uri`
(`s3://chart-predictive-models/india/mp/under-five-mortality/0.2.0-review/`).
Then run the **App Deploy** workflow by hand on `dev` with *register_release*
set to this manifest and *rescore_country* `IN`: after deploying it syncs the
bucket, registers and activates the release, and re-scores the stored
observed months.

Not yet carried over from v2: the heat/cool split (CHART scores the total
association against the reference) and per-district references.
