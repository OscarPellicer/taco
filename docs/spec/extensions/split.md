# Split Extension

- **Title:** Split
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/split/v2.0.0/schema.json`
- **Namespace:** `split`
- **Scope:** Sample
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](split/v2.0.0/schema.json) · [Example](split/examples/COLLECTION.json)

This extension records the partition of each sample, so every tool reads the same training, validation, and test sets.

## Level fields

| Field | Type | Nullable | Description |
| --- | --- | --- | --- |
| `split:split` | `string` | No | `train`, `validation`, `test`, or `excluded` |

`split:split` MUST appear at the `samples` level and nowhere else. Every sample MUST have one of the four values, and `split:counts` MUST match the stored rows. An `excluded` sample stays in the dataset but belongs to no partition, for example because it is a duplicate or overlaps another benchmark.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `split:counts` | object | Number of samples in each of `train`, `validation`, `test`, and `excluded`, including those with no samples |
| `split:strategy` | string | How the partitions were made: `random`, `stratified`, `manual`, `other`, `none`, or `unknown`. Optional |

The writer computes `split:counts` from the rows it writes; a producer does not supply it. A TACOCAT adds the counts of its partitions.

```json
"split:counts": {"train": 800, "validation": 100, "test": 95, "excluded": 0},
"split:strategy": "random"
```

| `split:strategy` | Meaning |
| --- | --- |
| `random` | Samples were assigned to partitions at random |
| `stratified` | Samples were assigned at random within groups, such as classes, so each partition keeps their proportions |
| `manual` | A person chose the partitions, for example by region or by scene |
| `other` | Another method |
| `none` | The samples were not split |
| `unknown` | The method is not known, for example a published split without documentation |

## Writer

```python
from taco.extensions.sample.split import Split, Strategy

taco.Level("samples", split=Split)
taco.Metadata(split=Split(split="train"))
taco.Collection(..., split=Strategy(strategy="random"))
```

`Strategy` needs `split=Split` at the `samples` level.

`taco.open_writer(..., partition_by="split:split")` writes one ZIP per partition.

## Versions

Version 2.0.0 follows TACO 4.0.0, where the level of one row per sample is `samples`, and adds the optional `split:strategy`. [Version 1.0.0](split/v1.0.0/schema.json) is the same extension at the `sample` level of TACO 3.0.0 and is valid only in a 3.0.0 dataset.
