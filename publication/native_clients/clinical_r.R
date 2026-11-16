# R client over authenticated HTTP on every stored map with a bipolar voltage field.
# Writes map ids and areas only.
args <- commandArgs(trailingOnly = TRUE)
source("examples/r/pulse_ep_client.R")
base <- Sys.getenv("PULSE_EP_BASE_URL")
token <- pe_login(Sys.getenv("PULSE_EP_USERNAME"), Sys.getenv("PULSE_EP_PASSWORD"), base_url = base)
bands <- list(c(0, 0.5), c(0.5, 1.5), c(1.5, 1e9))
rows <- list()
for (study in pe_list_studies(token, base_url = base)$id) {
  maps <- pe_list_maps(token, study, base_url = base)
  ids <- if (is.data.frame(maps)) maps$id else vapply(maps, function(m) m$id, numeric(1))
  for (id in ids) {
    one <- tryCatch({
      data.frame(
        map = id, band = c("0-0.5", "0.5-1.5", ">1.5"),
        openep_unmasked = pe_areas_per_interval(token, id, bands, "voltage_bipolar", base_url = base, method = "openep"),
        legacy_unmasked = pe_areas_per_interval(token, id, bands, "voltage_bipolar", distance = NULL, base_url = base, method = "triangle_mean"),
        contour_unmasked = pe_areas_per_interval(token, id, bands, "voltage_bipolar", distance = NULL, base_url = base, method = "piecewise_linear"),
        legacy_5mm = pe_areas_per_interval(token, id, bands, "voltage_bipolar", distance = 5, base_url = base, method = "triangle_mean"))
    }, error = function(e) NULL)
    if (!is.null(one)) rows[[length(rows) + 1L]] <- one
  }
}
out <- do.call(rbind, rows)
write.csv(out, args[1], row.names = FALSE)
cat(sprintf("R %s: %d maps, %d areas\n", as.character(getRversion()), length(unique(out$map)), 4L * nrow(out)))
