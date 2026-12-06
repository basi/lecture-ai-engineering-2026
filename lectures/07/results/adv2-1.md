# 第7回 発展2 の 2-1（自分で Blue/Green の切り替えと切り戻しをする）の記録

Codespaces で表示した出力を、ユーザーから受け取ったまま残す（`mask` を通してある）。変更は `lectures/07/patches/adv2-alias.patch`（problem.md の 2-1 の手順 1 のとおり）。

## A2-1-1：エイリアスを経由する構成にする plan（`terraform show -no-color day7.tfplan | mask`）

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  + create
  ~ update in-place
-/+ destroy and then create replacement
+/- create replacement and then destroy

Terraform will perform the following actions:

  # aws_api_gateway_deployment.chatbot must be replaced
+/- resource "aws_api_gateway_deployment" "chatbot" {
      ~ created_date = "2026-12-06T15:25:08Z" -> (known after apply)
      ~ id           = "1hzo1w" -> (known after apply)
      ~ triggers     = {
          - "redeployment" = "6cd5ff2683612278d7687be795f05d9002fd99d9"
        } -> (known after apply) # forces replacement
        # (3 unchanged attributes hidden)
    }

  # aws_api_gateway_integration.chat_post will be updated in-place
  ~ resource "aws_api_gateway_integration" "chat_post" {
        id                      = "agi-j1tuw1iy2m-xafvf0-POST"
      ~ uri                     = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat/invocations" -> (known after apply)
        # (18 unchanged attributes hidden)
    }

  # aws_api_gateway_stage.prod will be updated in-place
  ~ resource "aws_api_gateway_stage" "prod" {
      ~ deployment_id         = "1hzo1w" -> (known after apply)
        id                    = "ags-j1tuw1iy2m-prod"
        tags                  = {}
        # (15 unchanged attributes hidden)
    }

  # aws_lambda_alias.live will be created
  + resource "aws_lambda_alias" "live" {
      + arn              = (known after apply)
      + function_name    = "simplechat-chat"
      + function_version = (known after apply)
      + id               = (known after apply)
      + invoke_arn       = (known after apply)
      + name             = "live"
      + region           = "us-east-1"
    }

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ publish                        = false -> true
      ~ qualified_arn                  = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:$LATEST" -> (known after apply)
      ~ qualified_invoke_arn           = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:$LATEST/invocations" -> (known after apply)
        tags                           = {}
      ~ version                        = "$LATEST" -> (known after apply)
        # (28 unchanged attributes hidden)

        # (4 unchanged blocks hidden)
    }

  # aws_lambda_permission.api_gateway must be replaced
-/+ resource "aws_lambda_permission" "api_gateway" {
      ~ id                  = "AllowAPIGatewayInvoke" -> (known after apply)
      + qualifier           = "live" # forces replacement
      + statement_id_prefix = (known after apply)
        # (6 unchanged attributes hidden)
    }

Plan: 3 to add, 3 to change, 2 to destroy.

Changes to Outputs:
  + chat_lambda_latest_version = (known after apply)
```

- 置き換えは 2 つで、problem.md のとおり。
  - `aws_lambda_permission.api_gateway`：`qualifier` を足したため、先に消してから作る（`-/+`）。
  - `aws_api_gateway_deployment.chatbot`：`triggers` に入っている連携先の `uri` が変わるため、先に作ってから消す（`+/-`）。

## A2-1-2：apply と、最初の版

```text
Apply complete! Resources: 3 added, 3 changed, 2 destroyed.
$ terraform output chat_lambda_latest_version
"1"
```

エイリアス経由の確認（`python3 ../../lectures/07/ask.py --qualifier live --set hello 2>&1 | mask`）：

```text
開始: 2026-12-07 02:33:44 JST
関数: simplechat-chat:live
セット: hello（質問 1 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=1 | 200 | us.amazon.nova-lite-v1:0 | in=1 out=50 | stop=end_turn | dur=576.2ms | init=- | mem=90MB | 共有=なし | 2.53s | Hello! How can I assist you today? If yo…

== まとめ（ExecutedVersion ごと） ==
v=1
  件数 1 / エラー 0 / コールドスタート 0
  Duration 中央値 576.2ms（コールドスタートを除く） / 最大 576.2ms
  トークン 中央値 入力 1 / 出力 50
  stop: end_turn=1
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Hello | 件数 1 | 出力トークン 中央値 50 | stop: end_turn=1 | 回答の文字数 中央値 207
```

## A2-1-3：Green（model_id を Nova Micro に）を作り、10% だけ流す plan

`terraform.tfvars` は、`model_id = "us.amazon.nova-micro-v1:0"`、`stable_version = "1"`、`canary_weight  = 0.1`。

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_alias.live will be updated in-place
  ~ resource "aws_lambda_alias" "live" {
        id               = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:live"
        name             = "live"
        # (6 unchanged attributes hidden)

      + routing_config {
          + additional_version_weights = (known after apply)
        }
    }

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ qualified_arn                  = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:1" -> (known after apply)
      ~ qualified_invoke_arn           = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:1/invocations" -> (known after apply)
        tags                           = {}
      ~ version                        = "1" -> (known after apply)
        # (29 unchanged attributes hidden)

      ~ environment {
          ~ variables = {
              ~ "MODEL_ID"                = "us.amazon.nova-lite-v1:0" -> "us.amazon.nova-micro-v1:0"
                # (1 unchanged element hidden)
            }
        }

        # (3 unchanged blocks hidden)
    }

Plan: 0 to add, 2 to change, 0 to destroy.

Changes to Outputs:
  ~ chat_lambda_latest_version = "1" -> (known after apply)
  ~ model_id                   = "us.amazon.nova-lite-v1:0" -> "us.amazon.nova-micro-v1:0"
```
