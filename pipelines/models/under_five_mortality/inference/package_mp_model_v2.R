#!/usr/bin/env Rscript

# Package the modeller's Madhya Pradesh under-five v2 hand-over (22 Oct 2026)
# into the compact artifact CHART's R scorer reads. v2 replaces the August
# 2026 division-only analysis and supplies one MP-wide curve per age group.
#
# Only the state "under5" curve is packaged: the v2 guide recommends the state
# curve over the division BLUPs, and divisions and districts inherit it through
# the place hierarchy, each scored on its own temperatures.
#
# The hand-over files stay outside Git. Before writing, the packaged basis is
# checked against the modeller's validation_cases_u5.csv (tolerance 1e-3, as
# the hand-over requires of any port).
#
# Usage:
#   package_mp_model_v2.R <model_files dir> <output-compact.rds>
# where <model_files dir> holds u5_tmax_dlnm_models.json,
# area_lookup_district.csv and validation_cases_u5.csv.

suppressPackageStartupMessages({
  library(dlnm)
  library(jsonlite)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2) {
  stop("Usage: package_mp_model_v2.R <model_files dir> <output-compact.rds>")
}
source_dir <- normalizePath(args[[1]], mustWork = TRUE)
output_path <- args[[2]]
model_path <- file.path(source_dir, "u5_tmax_dlnm_models.json")
meta <- fromJSON(model_path, simplifyVector = TRUE)
if (!identical(meta$version, "MP_v2_2026_10_22")) {
  stop("Expected the MP v2 hand-over (MP_v2_2026_10_22), got ", meta$version)
}

curve_name <- "under5"
curve <- meta$models[[curve_name]]
if (is.null(curve)) stop("Hand-over has no state ", curve_name, " curve")

spec <- meta$crossbasis
if (!identical(spec$argvar$fun, "bs") || !identical(spec$arglag$fun, "strata")) {
  stop("Unexpected cross-basis in the hand-over")
}
lags <- as.integer(meta$lags)
basis <- list(
  lag = c(min(lags), max(lags)),
  argvar = list(
    fun = "bs",
    degree = as.integer(spec$argvar$degree),
    knots = as.numeric(spec$argvar$knots),
    Boundary.knots = as.numeric(spec$argvar$boundary_knots)
  ),
  arglag = list(fun = "strata", breaks = as.numeric(spec$arglag$breaks))
)
coefficients <- as.numeric(curve$coef)
covariance <- matrix(as.numeric(unlist(curve$vcov)), nrow = length(coefficients))

# The state's reference is its own 1991-2020 mean daily Tmax, the unweighted
# mean of its districts' references, as the hand-over's area lookup gives them.
districts <- read.csv(file.path(source_dir, "area_lookup_district.csv"))
reference <- mean(districts$ref_tmax_1991_2020)

# Check the basis and coefficients against the modeller's validation cases.
# CHART scores the total association (heat and cool lag days together), whose
# log odds ratio is the sum of the hand-over's heat and cool parts.
log_or_total <- function(profile, ref) {
  scored <- pmin(pmax(profile, basis$argvar$Boundary.knots[1]),
                 basis$argvar$Boundary.knots[2])
  cb <- crossbasis(matrix(scored, 1), lag = basis$lag,
                   argvar = basis$argvar, arglag = basis$arglag)
  cb_ref <- crossbasis(matrix(rep(ref, length(lags)), 1), lag = basis$lag,
                       argvar = basis$argvar, arglag = basis$arglag)
  difference <- as.numeric(cb[1, ] - cb_ref[1, ])
  c(
    log_or = sum(difference * coefficients),
    se = sqrt(as.numeric(t(difference) %*% covariance %*% difference))
  )
}
cases <- read.csv(file.path(source_dir, "validation_cases_u5.csv"),
                  check.names = FALSE)
worst <- 0
for (i in seq_len(nrow(cases))) {
  row <- cases[i, ]
  profile <- as.numeric(row[paste0("tmax_lag", lags)])
  ref <- as.numeric(row$ref_tmax)
  got <- log_or_total(profile, ref)
  heat <- row[[paste0("expected_log_or_heat_", curve_name)]]
  cool <- row[[paste0("expected_log_or_cool_", curve_name)]]
  worst <- max(worst, abs(got[["log_or"]] - (heat + cool)))
  # Where every lag day is on one side of the reference, the total's standard
  # error is that side's, so it is checked too.
  if (all(profile >= ref)) {
    worst <- max(worst, abs(got[["se"]] -
      row[[paste0("expected_se_heat_", curve_name)]]))
  } else if (all(profile <= ref)) {
    worst <- max(worst, abs(got[["se"]] -
      row[[paste0("expected_se_cool_", curve_name)]]))
  }
}
if (!is.finite(worst) || worst >= 1e-3) {
  stop(sprintf("Validation failed: max abs difference %.2e (limit 1e-3)", worst))
}
message(sprintf(
  "Validated against %d cases: max abs difference %.1e", nrow(cases), worst
))

n_deaths <- as.integer(curve$n_deaths)
n_referents <- as.integer(curve$n_referents)
bundle <- list(
  schema_version = 1L,
  model_family = "mortality_temperature_case_crossover_dlnm",
  country_code = "IN",
  outcome = "under_5_mortality",
  exposure = list(
    name = "daily_tmax_lag",
    description = "Daily maximum 2m air temperature at lag 0 through lag 3",
    unit = "Celsius",
    order = "newest_first",
    length = length(lags),
    interval = "day"
  ),
  output = list(effect_measure = "odds_ratio", confidence_level = 0.95),
  geography_levels = c("Madhya Pradesh" = "state"),
  areas = list(
    "Madhya Pradesh" = list(
      basis = basis,
      coefficients = coefficients,
      vcov = covariance,
      reference_temperature_c = reference,
      modelled_temperature_range_c = basis$argvar$Boundary.knots,
      # Case-crossover rows: each death and its referent days.
      n_model_rows = n_deaths + n_referents,
      n_training = n_deaths + n_referents,
      n_events = n_deaths,
      n_subjects = n_deaths,
      source_block = curve_name
    )
  ),
  provenance = list(
    version = "0.2.0-review",
    source_filename = basename(model_path),
    source_sha256 = strsplit(
      system2("sha256sum", shQuote(model_path), stdout = TRUE), " "
    )[[1]][[1]],
    source_version = meta$version,
    source_date = "2026-10-22",
    contains_respondent_rows = FALSE,
    review_status = "modeller-approval-required"
  )
)
dir.create(dirname(output_path), recursive = TRUE, showWarnings = FALSE)
saveRDS(bundle, output_path, version = 3, compress = "xz")
message("Wrote ", normalizePath(output_path, mustWork = TRUE))
