# Data, source, and historical selection provenance

This document transcribes recorded metadata. The underlying records retain their original bytes, hashes, clocks, and cohort labels. Scientific replay starts from packaged frozen inputs; the wrapper does not download archives or refit strategies.

## Upstream implementations

Origins and full commit identifiers were read from the native repositories. They are retained in `historical/provenance/source_snapshot.json`, SHA-256 `1ce9359c0e7dedf12cdb349d66d269984f3f0824ef13dc9f9b03803ff9519cc5`.

| Implementation | Recorded origin | Full commit |
|---|---|---|
| hdmm | https://github.com/dpcomp-org/hdmm.git | `5aa9df93a46eb0bfd6fdbd6c0cf3df83a84c16bd` |
| qs | https://github.com/cmla-psu/QuerySmasherMatrixMechanism.git | `221015545135c162b79dc850e842d65824b54dd7` |
| rpplus | https://github.com/cmla-psu/ResidualPlannerPlus.git | `ff021b7711a19ec08d9cd623f0785466e820d44f` |

Frozen exports and the adapters actually used remain separately hash-pinned. A repository commit identifies a source version; it does not assert that every upstream fitting option was used.

## Relation identities

| Relation | Events | Processed Parquet SHA-256 | Logical count SHA-256 |
|---|---:|---|---|
| Taxi 2023 | 38310226 | `e64eda6234fe204a8558f72f099a5ac2be9fbf95fefc1cdc804c021fb412e43a` | `5c1a3971e346e9b75c547d016035d56d8e4a8ca942901c90e94bebae85f4c5ed` |
| Taxi January 2022 public reference | 2463931 | `19dd80fc8cb1aaf86d33fb7d6b1ada074b483cb040a1643e74860c3485be8a15` | `af077f0231319e41a730b2f69fe7f92e8fd655178d946e285354da55db71878f` |
| Gowalla | 6442892 | `a3401ea6523b6d8138c233c39fa7c80fec90878b4576c45fc9a83841afd2a3b5` | `efa9e0fcbd22b0bbd6d000e8c8250f2d01c61651ec59c71c9401494dee53d13c` |

Both Taxi and Gowalla logical hashes use the confirmed encoding `<i8 C-order x,y,count rows; sorted(x,y); no header`. The exact Gowalla count metadata are preserved as `historical/provenance/gowalla_counts.json`, SHA-256 `a1cdc305bd041fff33d3df8a46c34daa893d47631e032dab9440f72a7e0a9a08`. Taxi local-date bins and Gowalla first-ten-timestamp-byte date parsing follow their original metadata. All parsed rows and duplicate records are retained. Taxi 2023 Parquet is a packaged replay input; Gowalla counts belong to the historical-record analysis, with no standalone Gowalla relation replay command.

Original count metadata are copied under `historical/provenance/`. Gowalla v71/v84 protocols and results remain under `historical/e5/original_native/results/collected_v97/fy-compute/results/`. Their input identities and reference-specific key choices are unchanged.

## Recorded raw-file download entries

The exact receipt `setup/DOWNLOAD_RESULT_v34.json` is packaged as `historical/provenance/download_receipt.json`, SHA-256 `9a6a23daed4048dd3a7f47005d5520f1c2bf3ec5f733da61cea214d3f18cfc84`. Every entry is listed below. These are file hashes, distinct from processed-relation and logical hashes. The receipt stores local paths, HTTP status, size, and hash; it does not store source URLs. No download URL is inferred here.

| Recorded filename | Bytes | SHA-256 |
|---|---:|---|
| `loc-gowalla_edges.txt.gz` | 6351523 | `ac54352b60aca48eb1c63e94e7002808a29fa232b090539a0088b4907c847421` |
| `yellow_tripdata_2023-02.parquet` | 47748012 | `4809e6aaac64f05a62d16a25d55713be1537ad64fc261e895eaf2d2120fe750a` |
| `yellow_tripdata_2023-01.parquet` | 47673370 | `32df6f67578fa86c484a6b5ef23a5281992ff085521082340b0f9e5889e9a572` |
| `yellow_tripdata_2023-03.parquet` | 56127762 | `e7d44943111b007bf0e7084863511886e0db29f862f9a96239383a1f86c6c26e` |
| `yellow_tripdata_2023-04.parquet` | 54222699 | `95c01c53c865e06489179bdecce3a59603697a1557c4d5d183c20ae13a144dc6` |
| `yellow_tripdata_2023-05.parquet` | 58654627 | `9bd7d1c557bb9d0413619ba296b4828b884852a70bd07f2230b83f080d9a8591` |
| `yellow_tripdata_2023-06.parquet` | 54999465 | `3e60e29b5df45683948b68acbfb503aa459d14162c610622585c6580fdbfc73a` |
| `yellow_tripdata_2023-07.parquet` | 48361828 | `98504ae351d920e9e0b61241f5707f90ee1588cfb199c378459234b5035805ab` |
| `yellow_tripdata_2023-08.parquet` | 48152353 | `84ce36a2f84fa14c12fd976c79a7d4f30c871f1782b08ca7c27bb76ab946e66b` |
| `yellow_tripdata_2023-09.parquet` | 47895515 | `091bf156bea5bb10bd217f5f12375f966f8789349af45d5ee4153e3e1e077a87` |
| `yellow_tripdata_2023-11.parquet` | 56094653 | `af203de0e73a92d640121f02a34326f25037d62380fc406237c87c2a4231ae58` |
| `yellow_tripdata_2023-10.parquet` | 59009059 | `dc5f069476d350df802ed8120f3b39ec321c34cfa905381e87f608c78ca0c645` |
| `yellow_tripdata_2022-01.parquet` | 38139949 | `797d6f008e67c3e3371b7f957ab97dbc2b38a9fb0ac083cb5eae4b0297b32372` |
| `yellow_tripdata_2023-12.parquet` | 56804275 | `ab4f4db11cb31484747f62eb507c13fcfaff290aaf59c13e6465dea0b1166b9c` |
| `taxi_zone_lookup.csv` | 12331 | `1a99e105092230f8620f301edcca7f80d3080642ff404d28ed957d3fa222c8ed` |

The v34 receipt covers the Gowalla edge archive, twelve Taxi 2023 monthly files, January 2022 public-reference data, and the zone lookup. The separately retained original `historical/provenance/gowalla_download_receipt_v20.json` contains all 16 download entries, their recorded URLs, and the check-in archive below; its SHA-256 is `da9af38b290b8fb80a60abdde7f58adfeab05c8d5828349bcb1e2073d1bccda9`.

| Check-in archive | Recorded value |
|---|---|
| URL | https://snap.stanford.edu/data/loc-gowalla_totalCheckins.txt.gz |
| Bytes | 105470044 |
| SHA-256 | `c1c3e19effba649b6c89aeab3c1f9459fad88cfdc2b460fc70fd54e295d83ea0` |
| Physical lines | 6442892 |
| Parsed five-field records | 6442892 |
| Blank lines | 0 |

The exact line-count/parse record is `historical/provenance/data_definition_v181.stdout`, SHA-256 `24372e4347f4ab26e8204c83dd12222dd68d99cabeeb7d115b663d6b86edb8a1`. The associated preprocessing receipt is `protected_preprocess_receipt_v35.json`, SHA-256 `a71868b2f0d1f52662c526f34d79c21a7ba8e0f34a5cdaf900211c5c532e9b1b`. The downloaded file contains 6,442,892 parsed records. The retained record also notes a public webpage summary of 6,442,890; the cause of that two-record difference is not established and is not attributed to duplicates.

## Public preprocessing freeze

`historical/provenance/public_freeze.json` is the exact master preprocessing-stage record, SHA-256 `91e10b34832408e9d56ccc7daad099522ef4fc20419c876091cc6845b256cd61`. The separate FY record named by its original preprocessing receipt is retained as `gowalla_fy_public_freeze.json`, SHA-256 `7c403350336e3610808850a6f5d622e38d84f543bdb5f07d509b3f53548b20f7`; the two originals are not overwritten or merged. They retain candidate grids, training/validation-day split, graph rule, and derived public-file hashes. Their `selected_lambda` is null and `validation_selection` is `PENDING`; those original stage fields are preserved. Each experiment's final `public_design.json` and protocol define its actual model and layout.

## Complete historical five-weight coverage freeze

The original `results/public_coverage_v103/selection_freeze.json` has SHA-256 `fb5c8c2b1583b812682e745856d674d5b5c6c8248862f3a245524e960fffbabc` and is packaged unchanged. Its JSON/CSV summary retains all 25 policy rows. The original freeze also preserves all 40 candidate records: eight alternatives at each of five epsilon values.

Weights are `0`, `1e-6`, `1e-4`, `0.01`, and `1`; epsilon values are `0.1`, `0.25`, `0.5`, `1`, and `2`. The fixed complete-service budget is 4 MiB. The objective is `(1-alpha)*mean_J(public128)+alpha*mean_J(uniform512)`, averaging the two cohorts separately. Selection uses numerical public risk and a fixed candidate-id tie rule.

The original disclosure records that this analysis was specified after the initial outcomes were inspected, did not use private MSE for selection, and did not read conditional CSV contents or raw counts at freeze time. Uniform512 is the coverage-design cohort in that analysis; Mixture512 does not enter its objective. The 512-query accuracy means do not certify a 512-by-512 covariance service under 4 MiB. These historical selections remain separate from the new analytic-Gaussian experiment and BF preparation control; calibration and certificate scopes are not transferred.

| Epsilon | Alpha | Selected layout | Frozen J_alpha | Charge (bytes) |
|---:|---:|---|---:|---:|
| 0.1 | 0.0 | ExactTime_Sother | 8179.006509743763 | 3826889 |
| 0.1 | 1e-06 | ExactTime_Sother | 8180.39338680411 | 3826889 |
| 0.1 | 0.0001 | ExactTime_Sother | 8317.694215778505 | 3826889 |
| 0.1 | 0.01 | ExactTime_identity | 9820.292459217406 | 3036922 |
| 0.1 | 1.0 | ExactTime_identity | 17628.340041384727 | 3036922 |
| 0.25 | 0.0 | ExactTime_Sother | 2699.4902446563246 | 3826470 |
| 0.25 | 1e-06 | ExactTime_Sother | 2700.8823600254177 | 3826470 |
| 0.25 | 0.0001 | ExactTime_Sother | 2838.7017815656304 | 3826470 |
| 0.25 | 0.01 | ExactTime_identity | 3201.00575818715 | 3036913 |
| 0.25 | 1.0 | ExactTime_identity | 4326.800050523929 | 3036913 |
| 0.5 | 0.0 | ExactTime_Sother | 1026.1492184698016 | 3826879 |
| 0.5 | 1e-06 | ExactTime_Sother | 1027.5429360727464 | 3826879 |
| 0.5 | 0.0001 | ExactTime_Sother | 1165.5209787642839 | 3826879 |
| 0.5 | 0.01 | ExactTime_identity | 1196.5435488267892 | 3037124 |
| 0.5 | 1.0 | ExactTime_identity | 1418.1318946363854 | 3037124 |
| 1.0 | 0.0 | ExactTime_Sother | 354.4903163258151 | 3826675 |
| 1.0 | 1e-06 | ExactTime_Sother | 355.8846784035389 | 3826675 |
| 1.0 | 0.0001 | ExactTime_identity | 406.6948047244896 | 3036954 |
| 1.0 | 0.01 | ExactTime_identity | 407.08168343944027 | 3036954 |
| 1.0 | 1.0 | ExactTime_identity | 445.76955493450595 | 3036954 |
| 2.0 | 0.0 | ExactTime_Sother | 111.33780108798608 | 3826818 |
| 2.0 | 1e-06 | ExactTime_Sother | 112.73239670608578 | 3826818 |
| 2.0 | 0.0001 | ExactTime_identity | 126.8881886958995 | 3036962 |
| 2.0 | 0.01 | ExactTime_identity | 126.95332252983177 | 3036962 |
| 2.0 | 1.0 | ExactTime_identity | 133.46670592305975 | 3036962 |

The CSV also retains J_public128, J_uniform512, and the original public-design SHA for every policy. All policies are included irrespective of the selected layout.
