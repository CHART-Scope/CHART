#!/usr/bin/env Rscript

# The packaged MP under-five v2 artifact: one Madhya Pradesh state block, which
# scores 1 at its own reference and reproduces the modeller's validation case 1
# (heat log OR 0.15186 for under-5 at ref 30.84 C, every lag day above it).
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
case_1 <- score_compact_association(
  store, "Madhya Pradesh",
  c(42.0299301147461, 41.7210922241211, 42.1683578491211, 41.4950180053711),
  ref = 30.84
)
stopifnot(abs(log(case_1$odds_ratio) - 0.151864952839253) < 1e-3)
message("Compact MP under-five v2 artifact validates and scores.")
