# Manual restore properties

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Manual restore properties](#manual-restore-properties-1)
<!-- toc:end -->

Render an explicit restore request against a synthetic archive manifest. Live restore requires the matching target confirmation, quiesced writers, scoped identity and a verified manifest chain.

The canonical values file is [`values-property-tests.yaml`](../values-property-tests.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[database recovery guide](../../../../docs/database-recovery.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Manual restore properties

| Name                      | Description                                                                         | Value  |
| ------------------------- | ----------------------------------------------------------------------------------- | ------ |
| `image`                   | Immutable private worker image including @sha256                                    | `""`   |
| `restore.manifest`        | Explicit immutable final manifest object in the backup bucket                       | `""`   |
| `restore.confirmDatabase` | Exact target database confirmation                                                  | `""`   |
| `restore.replaceExisting` | Explicit approval to replace the live target                                        | `true` |
| `restore.writesQuiesced`  | Operator confirmation that application writers and the backup CronJob are suspended | `true` |
| `storage.bucket`          | Private archive bucket                                                              | `""`   |
| `serviceAccount.gcpEmail` | Read-only Google service-account identity from Terraform                            | `""`   |

This table is generated from the canonical values annotations.
