# 第7回 発展2 の 2-2（AI に行わせ、人が報告を読んで承認する）の記録

Codespaces で表示した出力を、ユーザーから受け取ったまま残す（`mask` を通してある）。AI は Gemini CLI（`gemini -m flash --approval-mode default`）。

## A2-2-1：準備（人が行う）

`terraform.tfvars` の `model_id` を `"us.amazon.nova-lite-v1:0"` に戻し、`stable_version` と `canary_weight` の行を消した。2 つの値は、新しく作った `canary.auto.tfvars` に移した（`stable_version = "1"`、`canary_weight  = 0`）。ねらいは 2 つ。

- AI の Green の差分を、`maxTokens` の 1 か所にする。
- AI が、アカウント ID とメールアドレスの入った `terraform.tfvars` を開かずに済むようにする。

plan（`terraform show -no-color day7.tfplan | mask`）：

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ qualified_arn                  = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:2" -> (known after apply)
      ~ qualified_invoke_arn           = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:2/invocations" -> (known after apply)
        tags                           = {}
      ~ version                        = "2" -> (known after apply)
        # (29 unchanged attributes hidden)

      ~ environment {
          ~ variables = {
              ~ "MODEL_ID"                = "us.amazon.nova-micro-v1:0" -> "us.amazon.nova-lite-v1:0"
                # (1 unchanged element hidden)
            }
        }

        # (3 unchanged blocks hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.

Changes to Outputs:
  ~ chat_lambda_latest_version = "2" -> (known after apply)
  ~ model_id                   = "us.amazon.nova-micro-v1:0" -> "us.amazon.nova-lite-v1:0"
```

apply と、エイリアスの確認：

```text
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.
$ terraform output chat_lambda_latest_version
"3"
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 3 / エラー 0 / コールドスタート 0
  Duration 中央値 453.1ms（コールドスタートを除く） / 最大 809.7ms
  トークン 中央値 入力 1 / 出力 50
  stop: end_turn=3
  モデル: us.amazon.nova-lite-v1:0
```

- 新しい版 3 ができた（Nova Lite・元のコードで、中身は版 1 と同じ）。エイリアス `live` は、版 1 のまま。
