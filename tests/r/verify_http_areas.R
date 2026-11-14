# Invoked by verify_http_areas.py, which starts an isolated synthetic service.
source("examples/r/pulse_ep_client.R")
args <- commandArgs(trailingOnly = TRUE)
cases <- jsonlite::fromJSON(args[1], simplifyVector = FALSE)
max_difference <- 0
rows <- list()
for (case in cases) {
  actual <- pe_areas_per_interval(
    Sys.getenv("PULSE_EP_R_TEST_TOKEN"), case$map_id, lapply(case$intervals, unlist),
    case$scalar, distance = case$radius, base_url = args[2], method = case$method
  )
  expected <- unlist(case$expected)
  stopifnot(length(actual) == length(expected))
  delta <- max(abs(actual - expected))
  if (!is.finite(delta) || delta > 1e-9) {
    stop(sprintf("%s %s radius=%s: max error %g cm^2",
                 case$vendor, case$method, deparse(case$radius), delta))
  }
  rows[[length(rows) + 1]] <- data.frame(
    vendor = case$vendor, field = case$scalar, method = case$method,
    distance_mm = if (is.null(case$radius)) "unmasked" else as.character(case$radius),
    lower_mV = vapply(case$intervals, function(i) i[[1]], numeric(1)),
    upper_mV = vapply(case$intervals, function(i) i[[2]], numeric(1)),
    r_http_cm2 = actual, python_direct_cm2 = expected, difference_cm2 = actual - expected
  )
  max_difference <- max(max_difference, delta)
}
if (length(args) > 2) write.csv(do.call(rbind, rows), args[3], row.names = FALSE)
cat(sprintf("Native R over authenticated HTTP: %d cases, %d intervals; max difference %.12g cm^2\n",
            length(cases), sum(vapply(cases, function(x) length(x$expected), integer(1))),
            max_difference))
