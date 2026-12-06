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

## A2-1-3：apply と、新しい版

```text
Apply complete! Resources: 0 added, 2 changed, 0 destroyed.
$ terraform output chat_lambda_latest_version
"2"
```

## A2-1-4：カナリア（`python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 30 2>&1 | mask` のまとめ）

```text
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 27 / エラー 0 / コールドスタート 0
  Duration 中央値 610.3ms（コールドスタートを除く） / 最大 1577.9ms
  トークン 中央値 入力 1 / 出力 52
  stop: end_turn=27
  モデル: us.amazon.nova-lite-v1:0
v=2
  件数 3 / エラー 0 / コールドスタート 1
  Duration 中央値 417.0ms（コールドスタートを除く） / 最大 2486.6ms
  トークン 中央値 入力 1 / 出力 51
  stop: end_turn=3
  モデル: us.amazon.nova-micro-v1:0

== まとめ（質問ごと） ==
Hello | 件数 30 | 出力トークン 中央値 52 | stop: end_turn=30 | 回答の文字数 中央値 215
```

## A2-1-4：ログで見た、版ごとのモデル

```text
$ aws logs tail /aws/lambda/simplechat-chat --since 10m --filter-pattern '"Using model"' 2>&1 | mask | awk '{print $2, $NF}' | sort | uniq -c
     28 2026/12/06/[1]de25fb466d704861ac63ecafa0ebc7f6 us.amazon.nova-lite-v1:0
      3 2026/12/06/[2]e<ACCOUNT_ID>95fbaf9fb5ec70c193d us.amazon.nova-micro-v1:0
$ aws logs tail /aws/lambda/simplechat-chat --since 10m --filter-pattern '?Error ?ERROR' 2>&1 | mask; echo "(Error の行はここまで)"
(Error の行はここまで)
```

- `[1]` の 28 回は、カナリアの 27 回と、A2-1-2 の確認の 1 回。
- `[2]` のログストリームの名前に、12 桁の数字が偶然並んでいて、`mask` が `<ACCOUNT_ID>` に置き換えた（アカウント ID ではない。伏せすぎで、安全側）。

## A2-1-4：版 1 と版 2 を直接、5 問ずつ呼んだ結果

```text
開始: 2026-12-07 02:40:14 JST
関数: simplechat-chat:1
セット: basic（質問 5 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=1 | 200 | us.amazon.nova-lite-v1:0 | in=1 out=31 | stop=end_turn | dur=497.6ms | init=- | mem=90MB | 共有=なし | 2.22s | Hello! How can I assist you today? If yo…
#02 | 桃太郎の話を3行で教えて | v=1 | 200 | us.amazon.nova-lite-v1:0 | in=11 out=109 | stop=end_turn | dur=1486.9ms | init=- | mem=90MB | 共有=なし | 3.03s | 桃太郎は魔法の桃を食べて生まれ、お供の犬、猿、雉に導かれ、悪鬼を退治し、悪者の隠…
#03 | Terraform とは… | v=1 | 200 | us.amazon.nova-lite-v1:0 | in=6 out=512 | stop=max_tokens | dur=3384.0ms | init=- | mem=90MB | 共有=なし | 5.20s | Terraform は、インフラストラクチャをコードとして管理するためのオープン…
#04 | AWS Lambda の… | v=1 | 200 | us.amazon.nova-lite-v1:0 | in=12 out=512 | stop=max_tokens | dur=3178.9ms | init=- | mem=90MB | 共有=なし | 4.97s | AWS Lambda における「コールドスタート」とは、Lambda 関数が初め…
#05 | LLM 講座について教え… | v=1 | 200 | us.amazon.nova-lite-v1:0 | in=8 out=512 | stop=max_tokens | dur=4060.6ms | init=- | mem=90MB | 共有=なし | 5.84s | もちろんです！LLM（Master of Laws）講座について詳しく説明します…

== まとめ（ExecutedVersion ごと） ==
v=1
  件数 5 / エラー 0 / コールドスタート 0
  Duration 中央値 3178.9ms（コールドスタートを除く） / 最大 4060.6ms
  トークン 中央値 入力 8 / 出力 512
  stop: max_tokens=3 end_turn=2
  モデル: us.amazon.nova-lite-v1:0
```

```text
開始: 2026-12-07 02:41:20 JST
関数: simplechat-chat:2
セット: basic（質問 5 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=2 | 200 | us.amazon.nova-micro-v1:0 | in=1 out=31 | stop=end_turn | dur=444.1ms | init=- | mem=90MB | 共有=なし | 2.56s | Hello! How can I assist you today? Wheth…
#02 | 桃太郎の話を3行で教えて | v=2 | 200 | us.amazon.nova-micro-v1:0 | in=11 out=74 | stop=end_turn | dur=687.6ms | init=- | mem=90MB | 共有=なし | 2.26s | 桃太郎は、大きな桃から人間になった鬼退治の勇者です。彼は旅の途中で犬、猿、キジの…
#03 | Terraform とは… | v=2 | 200 | us.amazon.nova-micro-v1:0 | in=6 out=473 | stop=end_turn | dur=2040.6ms | init=- | mem=90MB | 共有=なし | 4.06s | Terraform は HashiCorp が開発したオープンソースのインフラス…
#04 | AWS Lambda の… | v=2 | 200 | us.amazon.nova-micro-v1:0 | in=12 out=400 | stop=end_turn | dur=2099.7ms | init=- | mem=90MB | 共有=なし | 3.65s | AWS Lambda のコールドスタートとは、特定のトリガー（例えば、イベント通…
#05 | LLM 講座について教え… | v=2 | 200 | us.amazon.nova-micro-v1:0 | in=8 out=512 | stop=max_tokens | dur=2373.8ms | init=- | mem=90MB | 共有=なし | 4.18s | LLM（Large Language Model）講座は、人工知能（AI）の分野…

== まとめ（ExecutedVersion ごと） ==
v=2
  件数 5 / エラー 0 / コールドスタート 0
  Duration 中央値 2040.6ms（コールドスタートを除く） / 最大 2373.8ms
  トークン 中央値 入力 8 / 出力 400
  stop: end_turn=4 max_tokens=1
  モデル: us.amazon.nova-micro-v1:0
```

## A2-1-5：全体を切り替える（`stable_version = "2"`、`canary_weight = 0`）

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_alias.live will be updated in-place
  ~ resource "aws_lambda_alias" "live" {
      ~ function_version = "1" -> "2"
        id               = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:live"
        name             = "live"
        # (5 unchanged attributes hidden)

      - routing_config {
          - additional_version_weights = {
              - "2" = 0.1
            } -> null
        }
    }

Plan: 0 to add, 1 to change, 0 to destroy.

Apply complete! Resources: 0 added, 1 changed, 0 destroyed.
```

切り替えたあと、エイリアス `live` を 10 回（`ask.py --qualifier live --set hello --repeat 10` のまとめ）：

```text
== まとめ（ExecutedVersion ごと） ==
v=2
  件数 10 / エラー 0 / コールドスタート 0
  Duration 中央値 431.3ms（コールドスタートを除く） / 最大 565.8ms
  トークン 中央値 入力 1 / 出力 32
  stop: end_turn=10
  モデル: us.amazon.nova-micro-v1:0
```

## A2-1-6：切り戻す（`stable_version = "1"`）

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_alias.live will be updated in-place
  ~ resource "aws_lambda_alias" "live" {
      ~ function_version = "2" -> "1"
        id               = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:live"
        name             = "live"
        # (5 unchanged attributes hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.
```

`time terraform plan -out=day7.tfplan` の最後（ユーザーが画面から写したもの）：

```text
Saved the plan to: day7.tfplan

To perform exactly these actions, run the following command to apply:
    terraform apply "day7.tfplan"
Releasing state lock. This may take a few moments...

real    0m17.992s
user    0m5.935s
sys     0m1.358s
```

```text
$ time terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log | grep -E '^(Apply complete|Error)'
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.

real    0m12.486s
user    0m4.178s
sys     0m0.788s
```

切り戻しを始めたときの `date +%T` は `17:46:04`、確認を終えたあとは `17:48:12`（Codespaces の時刻。UTC）。始めてから確かめ終えるまで、2 分 8 秒。

切り戻したあと、エイリアス `live` を 10 回（まとめ）：

```text
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 10 / エラー 0 / コールドスタート 1
  Duration 中央値 477.4ms（コールドスタートを除く） / 最大 2488.8ms
  トークン 中央値 入力 1 / 出力 51
  stop: end_turn=10
  モデル: us.amazon.nova-lite-v1:0
```

- 切り戻した直後の 1 回目は、コールドスタートだった（最大 2,488.8 ms）。版 2 に切り替えていた間に、版 1 の実行環境が片付けられていたと考えられる。

## A2-1-7：Terraform を通さずに、CLI でエイリアスを版 2 に向ける

```text
$ time aws lambda update-alias --function-name simplechat-chat --name live --function-version 2 --query FunctionVersion --output text 2>&1 | mask
2

real    0m1.643s
user    0m0.667s
sys     0m0.201s
```

そのあとの plan（`terraform show -no-color day7.tfplan | mask`）。plan の画面の表示（読み込みの行）は、アカウント ID とメールアドレスが出るので、残さない。

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_alias.live will be updated in-place
  ~ resource "aws_lambda_alias" "live" {
      ~ function_version = "2" -> "1"
        id               = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:live"
        name             = "live"
        # (5 unchanged attributes hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.
```

実物をコードにそろえる apply をしたあと、エイリアス `live` を 3 回（まとめ）。apply の行は、受け取っていない。

```text
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 3 / エラー 0 / コールドスタート 0
  Duration 中央値 570.4ms（コールドスタートを除く） / 最大 1255.9ms
  トークン 中央値 入力 1 / 出力 50
  stop: end_turn=3
  モデル: us.amazon.nova-lite-v1:0
```

画面で「会話をクリア」のあとに 1 問聞いて、回答が返った（ユーザーの報告）。API Gateway からエイリアス経由で呼べている。
