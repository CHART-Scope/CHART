#!/usr/bin/env Rscript

# The packaged MP under-five v2 artifact: one Madhya Pradesh state block that
# scores 1 at its own reference. Given the hand-over's validation_cases_u5.csv
# as a second argument, it also reproduces the first case whose lag days all
# sit above its reference (the modeller's values stay outside Git).
args <- commandArgs(trailingOnly = TRUE)
artifact <- if (length(args)) args[[1]] else file.path(
  "pipelines", "models", "under_five_mortality", "model",
  "IN_MP_under5_mortality_tmax_v0.2.0-review.rds"
)
source(file.path("pipelines", "models", "inference", "adapters", "score_core.R"))
source(file.path("pipelines", "models", "inference", "adapters", "compact_score.R"))
store <- load_compact_bundle(artifact)
block <- store$bundle$areas[["Madhya Pradesh"]]
stopifnot(
  identical(store$bundle$outcome, "under_5_mortality"),
  identical(names(store$bundle$areas), "Madhya Pradesh"),
  identical(unname(store$bundle$geography_levels[["Madhya Pradesh"]]), "state"),
  identical(store$bundle$provenance$source_version, "MP_v2_2026_10_22"),
  identical(block$n_events, 4328L),
  identical(block$n_training, 4328L + 18991L)
)
reference <- block$reference_temperature_c
at_reference <- score_compact_association(store, "Madhya Pradesh", rep(reference, 4))
stopifnot(
  identical(at_reference$odds_ratio, 1),
  identical(at_reference$geography_level, "state"),
  identical(at_reference$effect_measure, "odds_ratio")
)
if (length(args) >= 2) {
  cases <- read.csv(args[[2]])
  lags <- paste0("tmax_lag", 0:3)
  above <- cases[apply(cases[, lags] > cases$ref_tmax, 1, all), ][1, ]
  scored <- score_compact_association(
    store, "Madhya Pradesh", unlist(above[, lags]), ref = above$ref_tmax
  )
  stopifnot(abs(log(scored$odds_ratio) - above$expected_log_or_heat_under5) < 1e-3)
}
message("Compact MP under-five v2 artifact validates and scores.")
