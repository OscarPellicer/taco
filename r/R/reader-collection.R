.parse_collection <- function(document) {
  jsonlite::fromJSON(document, simplifyVector = FALSE)
}
