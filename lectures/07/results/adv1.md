# 第7回 発展1（LLM の接続先を Gemini API に変える）の記録

Codespaces で表示した出力を、ユーザーから受け取ったまま残す（`mask` を通してある）。変更は `lectures/07/patches/adv1-gemini.patch`。

## A1-0：始める前の確認

```text
$ (cd /workspaces/lecture-ai-engineering-2026 && git status --short simplechat) &&
grep -n '^model_id' terraform.tfvars &&
terraform plan -no-color 2>&1 | grep -E '^(Plan:|No changes)'
21:model_id = "us.amazon.nova-lite-v1:0"
No changes. Your infrastructure matches the configuration.
```

## A1-1：Gemini API に直接 5 通り送る（`python3 ../../lectures/07/gemini_probe.py 2>&1 | mask`）

成功を期待する 2 つと、わざと失敗させる 3 つ。2026-12-07 に Codespaces から送った。

```text
set
モデル: gemini-3.5-flash-lite / 要求 5 通り / 間隔 2 秒
[1/5] ok_default  HTTP 200  2.18 秒
  finishReason: STOP
  回答の先頭: 桃から生まれた桃太郎が、犬・猿・キジを仲間にして鬼ヶ島へ行き、見事に鬼を退治して宝を持ち帰るお話です。
  usageMetadata: promptTokenCount=9 candidatesTokenCount=37 thoughtsTokenCount=- totalTokenCount=46
  modelVersion: gemini-3.5-flash-lite
[2/5] ok_minimal  HTTP 200  1.81 秒
  finishReason: STOP
  回答の先頭: おばあちゃんが川から拾った桃から生まれた桃太郎が、犬・猿・キジを仲間にして鬼ヶ島へ行き、見事に鬼を退治して宝物を持って村…
  usageMetadata: promptTokenCount=9 candidatesTokenCount=46 thoughtsTokenCount=- totalTokenCount=55
  modelVersion: gemini-3.5-flash-lite
[3/5] bad_role  HTTP 200  0.85 秒
  finishReason: STOP
  回答の先頭: おばあさんが川から拾った桃から生まれた桃太郎が、犬・猿・キジを仲間にして鬼ヶ島へ向かいます。⏎道中で得た仲間たちと協力し…
  usageMetadata: promptTokenCount=14 candidatesTokenCount=75 thoughtsTokenCount=- totalTokenCount=89
  modelVersion: gemini-3.5-flash-lite
[4/5] bad_model  HTTP 404  0.05 秒
  error.code: 404
  error.status: NOT_FOUND
  error.message: models/gemini-0.0-no-such-model is not found for API version v1beta, or is not supported for generateContent. Call ModelService.ListModels to see the list of available models and their supported metho…
[5/5] bad_key  HTTP 400  0.02 秒
  error.code: 400
  error.status: INVALID_ARGUMENT
  error.message: API key not valid. Please pass a valid API key.
  error.details の reason: API_KEY_INVALID

状態コード: ok_default=200  ok_minimal=200  bad_role=200  bad_model=404  bad_key=400
```

- 思考の指定なしと `thinkingLevel: minimal` のどちらも、`thoughtsTokenCount` が無かった（思考のトークンを使っていない）。`minimal` は受け付けられたので、パッチの設定はそのまま使う。
- 役割を `assistant` にした要求（user → assistant → user）は、400 ではなく 200 で答えた。`promptTokenCount` が 14 で、1 問だけの 9 より多いので、3 つの発言はすべて入力に入っている。
- 無効なキーは、401・403 ではなく 400（`INVALID_ARGUMENT`、reason は `API_KEY_INVALID`）だった。

## A1-2：API キーを Secrets Manager に保存する

```text
$ test -n "$GEMINI_API_KEY" && echo set &&
aws secretsmanager create-secret --name simplechat/gemini-api-key --secret-string "$GEMINI_API_KEY" --query Name --output text 2>&1 | mask
set
simplechat/gemini-api-key
```

## A1-3：パッチと model_id の変更の plan（`terraform show -no-color day7.tfplan | mask`）

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  + create
  ~ update in-place

Terraform will perform the following actions:

  # aws_iam_role_policy.chat_lambda_gemini_secret will be created
  + resource "aws_iam_role_policy" "chat_lambda_gemini_secret" {
      + id          = (known after apply)
      + name        = "gemini-secret-read"
      + name_prefix = (known after apply)
      + policy      = jsonencode(
            {
              + Statement = [
                  + {
                      + Action   = "secretsmanager:GetSecretValue"
                      + Effect   = "Allow"
                      + Resource = "arn:aws:secretsmanager:us-east-1:<ACCOUNT_ID>:secret:simplechat/gemini-api-key-mkOYQ1"
                    },
                ]
              + Version   = "2012-10-17"
            }
        )
      + role        = "simplechat-chat-lambda-role"
    }

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ last_modified                  = "2026-12-06T17:04:32.000+0000" -> (known after apply)
      ~ source_code_hash               = "97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM=" -> "lq+lfauR0IT61Zco1qGWo2wVtg3vKuhJsWJMQBjNNzM="
        tags                           = {}
        # (30 unchanged attributes hidden)

      ~ environment {
          ~ variables = {
              + "GEMINI_SECRET_ARN"       = "arn:aws:secretsmanager:us-east-1:<ACCOUNT_ID>:secret:simplechat/gemini-api-key-mkOYQ1"
              ~ "MODEL_ID"                = "us.amazon.nova-lite-v1:0" -> "gemini-3.5-flash-lite"
                # (1 unchanged element hidden)
            }
        }

        # (3 unchanged blocks hidden)
    }

Plan: 1 to add, 1 to change, 0 to destroy.

Changes to Outputs:
  ~ model_id                   = "us.amazon.nova-lite-v1:0" -> "gemini-3.5-flash-lite"
```
