# 第7回 実装（応答の指示を足す）の記録

Codespaces で表示した出力を、ユーザーから受け取ったまま残す（`mask` を通してある）。変更は `lectures/07/patches/impl-system-prompt.patch`（`index.py` の `request_payload` に `"system"` を足す 1 か所）。

## I-2：plan（`terraform show -no-color day7.tfplan | mask`）

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ last_modified                  = "2026-12-06T15:25:00.439+0000" -> (known after apply)
      ~ source_code_hash               = "97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM=" -> "IYeNkx43HYdBCTQ5MHiT24zbDkIpABBJDRHb4/boajY="
        tags                           = {}
        # (30 unchanged attributes hidden)

        # (4 unchanged blocks hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.
```
