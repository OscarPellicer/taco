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


#' Open a TACO dataset
#'
#' @param source One or more dataset paths or URLs.
#' @return A `taco_dataset` with its resolved sources, collection and contract.
#' @export
open_dataset <- function(source) {
  native <- .Call(taco_r_open_all, source)
  sources <- vapply(native, function(dataset) .Call(taco_r_dataset, dataset)[["source"]], character(1))
  collection <- .parse_collection(.Call(taco_r_collection, native))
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
