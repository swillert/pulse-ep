# Run from the checkout root with Rscript --vanilla tests/r/test_area_methods.R
source("examples/r/pulse_ep_client.R")
requests <- list()
confirm_method <- TRUE
radius_mode <- "echo"
mock <- function(req) {
  payload <- jsonlite::fromJSON(req$body$data, simplifyVector = FALSE)
  requests[[length(requests) + 1L]] <<- payload
  result <- list(areas = list(0.5))
  if (confirm_method) result$method <- payload$method
  if (radius_mode == "echo") result["distance_threshold_mm"] <- list(payload$distance)
  if (radius_mode == "zero") result$distance_threshold_mm <- 0
  httr2::response(status_code = 200L,
                  headers = list(`Content-Type` = "application/json"),
                  body = charToRaw(as.character(jsonlite::toJSON(result, auto_unbox = TRUE, null = "null"))))
}
call_area <- function(...) {
  pe_areas_per_interval("synthetic-token", 1L, list(c(0, 0.5)), base_url = "http://localhost:5000", ...)
}
httr2::with_mocked_responses(mock, {
  stopifnot(identical(call_area(), 0.5))
  stopifnot(requests[[1L]]$method == "triangle_mean", requests[[1L]]$distance == 5)
  stopifnot(identical(call_area(method = "openep"), 0.5))
  stopifnot("distance" %in% names(requests[[2L]]), is.null(requests[[2L]]$distance))
  stopifnot(identical(call_area(method = "openep", distance = 0), 0.5))
  stopifnot(requests[[3L]]$method == "openep", requests[[3L]]$distance == 0)
  stopifnot(identical(call_area(method = "piecewise_linear", distance = NULL), 0.5))
  stopifnot(is.null(requests[[4L]]$distance))
  radius_mode <- "zero"
  stopifnot(inherits(try(call_area(method = "openep"), silent = TRUE), "try-error"))
  radius_mode <- "missing"
  stopifnot(inherits(try(call_area(method = "openep"), silent = TRUE), "try-error"))
  confirm_method <- FALSE
  stopifnot(inherits(try(call_area(method = "openep"), silent = TRUE), "try-error"))
  # Older servers still answer the original method.
  stopifnot(identical(call_area(), 0.5))
})
