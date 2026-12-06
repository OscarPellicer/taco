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


# Quote text as a Python string, as the Python, Julia and JavaScript readers do too.
.python_string <- function(text) {
  paste0("'", gsub("'", "\\'", gsub("\\", "\\\\", text, fixed = TRUE), fixed = TRUE), "'")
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
