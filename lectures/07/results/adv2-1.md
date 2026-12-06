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
