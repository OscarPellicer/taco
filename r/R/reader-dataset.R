.build_contract <- function(collection) {
  metadata <- collection[["taco:metadata"]]
  structure <- collection[["taco:structure"]]
  structure <- unlist(structure, use.names = FALSE)
  base::structure(
    list(
      structure = structure,
      metadata = metadata,
      levels = names(metadata)
    ),
    class = c("taco_contract", "list")
  )
}


# Quote text as a Python string literal that evaluates back to it, as the Python,
# Julia and JavaScript readers do too: backslash, quote and control characters are
# escaped, and a byte that is not UTF-8 becomes the lone surrogate os.fsdecode gives.
.python_string <- function(text) {
  if (identical(Encoding(text), "latin1")) {
    text <- enc2utf8(text)
  }
  bytes <- as.integer(charToRaw(text))
  quoted <- character(0)
  i <- 1L
  while (i <= length(bytes)) {
    width <- .utf8_width(bytes, i)
    if (width == 0L) {
      quoted <- c(quoted, sprintf("\\udc%02x", bytes[[i]]))
      i <- i + 1L
      next
    }
    char <- rawToChar(as.raw(bytes[i:(i + width - 1L)]))
    Encoding(char) <- "UTF-8"
    quoted <- c(quoted, .python_escape(utf8ToInt(char), char))
    i <- i + width
  }
  paste0("'", paste(quoted, collapse = ""), "'")
}


# The length of the UTF-8 character that starts at byte i, or 0 when it is not valid UTF-8.
.utf8_width <- function(bytes, i) {
  lead <- bytes[[i]]
  width <- if (lead < 0x80) 1L else if (lead >= 0xC2 && lead <= 0xDF) 2L else
    if (lead >= 0xE0 && lead <= 0xEF) 3L else if (lead >= 0xF0 && lead <= 0xF4) 4L else 0L
  last <- i + width - 1L
  if (width == 0L || last > length(bytes) || !validUTF8(rawToChar(as.raw(bytes[i:last])))) {
    return(0L)
  }
  width
}


.python_escape <- function(code, char) {
  short <- c(`92` = "\\\\", `39` = "\\'", `10` = "\\n", `13` = "\\r", `9` = "\\t")
  if (as.character(code) %in% names(short)) {
    return(short[[as.character(code)]])
  }
  if (code < 0x20 || (code >= 0x7F && code <= 0x9F)) {
    return(sprintf("\\x%02x", code))
  }
  char
}


# taco reads TACO 3.0.0 datasets, whose levels the core renames, until 1.0.0.
.warn_legacy <- function(collection, source) {
  if (identical(collection[["taco:version"]], "3.0.0")) {
    warning(
      sprintf(
        paste0(
          "%s is a TACO 3.0.0 dataset, which taco reads only until version 1.0.0. ",
          "Convert it to TACO 4.0.0 in Python with taco.export(%s, output, sql='SELECT * FROM samples')."
        ),
        source, .python_string(source)
      ),
      call. = FALSE
    )
  }
  invisible(NULL)
}


#' Open a TACO dataset
#'
#' @param source One or more dataset paths or URLs.
#' @return A `taco_dataset` with its resolved sources, collection and contract.
#' @export
open_dataset <- function(source) {
  native <- .Call(taco_r_open_all, source)
  sources <- vapply(native, function(dataset) .Call(taco_r_dataset, dataset)[["source"]], character(1))
  collection <- .parse_collection(.Call(taco_r_collection, native))
  .warn_legacy(collection, source[[1]])
  base::structure(
    list(
      sources = sources,
      collection = collection,
      contract = .build_contract(collection),
      `_opened` = native
    ),
    class = c("taco_dataset", "list")
  )
}
