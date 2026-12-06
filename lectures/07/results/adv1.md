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

## A1-4：apply

```text
Apply complete! Resources: 1 added, 1 changed, 0 destroyed.
```

## A1-4：画面（「会話をクリア」のあと、「LLM講座について」）の回答の最初の 1 文

```text
LLM（大規模言語モデル：Large Language Model）講座は、ChatGPTやClaudeなどの生成AIの基盤となる技術を学び、ビジネスや開発に活かすためのプログラムです。
```

## A1-4：`python3 ../../lectures/07/ask.py --set basic --sleep 4 2>&1 | mask`

```text
開始: 2026-12-07 02:19:07 JST
関数: simplechat-chat
セット: basic（質問 5 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=$LATEST | 200 | gemini-3.5-flash-lite | in=2 out=9 | stop=STOP | dur=2145.2ms | init=- | mem=91MB | 共有=なし | 3.90s | Hello! How can I help you today?
#02 | 桃太郎の話を3行で教えて | v=$LATEST | 200 | gemini-3.5-flash-lite | in=9 out=32 | stop=STOP | dur=3139.0ms | init=- | mem=91MB | 共有=なし | 4.68s | 桃から生まれた桃太郎が、犬・猿・キジを仲間にして鬼ヶ島へ行き、見事に鬼を退治する…
#03 | Terraform とは… | v=$LATEST | 200 | gemini-3.5-flash-lite | in=7 out=508 | stop=MAX_TOKENS | dur=6596.8ms | init=- | mem=92MB | 共有=なし | 8.33s | **Terraform（テラフォーム）**とは、HashiCorp社が開発した、…
#04 | AWS Lambda の… | v=$LATEST | 200 | gemini-3.5-flash-lite | in=11 out=508 | stop=MAX_TOKENS | dur=6852.5ms | init=- | mem=92MB | 共有=なし | 8.55s | AWS Lambdaの**コールドスタート（Cold Start）**とは、La…
#05 | LLM 講座について教え… | v=$LATEST | 200 | gemini-3.5-flash-lite | in=7 out=508 | stop=MAX_TOKENS | dur=2569.5ms | init=- | mem=92MB | 共有=なし | 4.23s | **LLM（大規模言語モデル）講座**についてですね。⏎近年、生成AIの普及に伴…

== まとめ（ExecutedVersion ごと） ==
v=$LATEST
  件数 5 / エラー 0 / コールドスタート 0
  Duration 中央値 3139.0ms（コールドスタートを除く） / 最大 6852.5ms
  トークン 中央値 入力 7 / 出力 508
  stop: MAX_TOKENS=3 STOP=2
  モデル: gemini-3.5-flash-lite

== まとめ（質問ごと） ==
Hello | 件数 1 | 出力トークン 中央値 9 | stop: STOP=1 | 回答の文字数 中央値 32
桃太郎の話を3行で教えて | 件数 1 | 出力トークン 中央値 32 | stop: STOP=1 | 回答の文字数 中央値 42
Terraform とは何ですか？ | 件数 1 | 出力トークン 中央値 508 | stop: MAX_TOKENS=1 | 回答の文字数 中央値 1117
AWS Lambda のコールドスタートとは何ですか？ | 件数 1 | 出力トークン 中央値 508 | stop: MAX_TOKENS=1 | 回答の文字数 中央値 1053
LLM 講座について教えて | 件数 1 | 出力トークン 中央値 508 | stop: MAX_TOKENS=1 | 回答の文字数 中央値 1024
```

## A1-4：Lambda のログ（最初の 6 行。画面からの 1 回目と、ask.py の 1 回目）

```text
2026-12-06T17:18:27.611000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Using model: gemini-3.5-flash-lite
2026-12-06T17:18:36.435000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Gemini response: {"candidates": [{"content": {"parts": [{"text": "LLM（"}, {"text": "大規模言語モデル：Large Language Model）講座は、ChatGPTやClaudeなどの生成AIの基盤となる技術を学び、ビジネスや開発に活かすためのプログラムです。\n\n近年、AIの急激な普及に伴い、社会人から学生まで非常に人気が高まっています。\n\nLLM講座について、**「学べる内容」「対象者別のおすすめ」「選ぶ際のポイント」**に分けて解説します。\n\n---\n\n### 1. LLM講座で学べる主な内容\n講座のレベル（入門・実践・開発）によって異なりますが、一般的に以下のような内容を学びます。\n\n*   **基礎知識:** LLMの仕組み、歴史、できること・できないこと（ハルシネーションなど）\n*   **プロンプトエンジニアリング:** AIから望む回答を引き出すための指示出しの技術\n*   **APIの活用:** OpenAI（ChatGPT）などのAPIを使った簡単なアプリ連携\n*   **ノーコード・ローコード開発:** プログラミングなしでAIチャットボットを作る方法（DifyやMakeなど）\n*   **RAG（検索拡張生成）:** 社内文書やPDFをLLMに読み込ませて回答させる最新技術\n*   **Fine-tuning（ファインチューニング）:** LLMに特定のデータを与えてカスタマイズする技術\n*   **AI倫理・セキュリティ:** 著作権、情報漏洩リスク、プロンプトインジェクション対策\n\n---\n\n### 2. 対象者別：どんな講座を選ぶべきか？\n\n#### ① ビジネスパーソン・非エンジニア向け\n*   **目的:** 業務効率化、プロンプトのスキルアップ、AIツールの活用\n*   **内容:** ChatGPTの基本的な使い方、議事録作成、資料作成、ノーコードでの業務自動化\n*   **おすすめツール:** ChatGPT, Copilot, Dify\n\n#### ② プログラマー・エンジニア向け\n*   **目的:** LLMを使ったアプリケーション開発、RAGやエージェントシステムの構築\n*   **内容:** Pythonの基礎、LangChain/LlamaIndexなどのフレームワーク、API連携、ベクトルデータベース\n*   **おすすめ言語:** Python\n\n#### ③ 経営者・マネージャー向け\n*   **目的:** AI導入の戦略立案、ROI（投資対効果）の評価、リスク管理\n*   **内容:** AIプロジェクトのマネジメント、セキュリティとガバナンス、ユ"}], "role": "model"}, "finishReason": "MAX_TOKENS", "index": 0}], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 515, "totalTokenCount": 520, "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 5}], "serviceTier": "standard"}, "modelVersion": "gemini-3.5-flash-lite", "responseId": "5pgVa_61Dt7i0_gP_YaZyQo"}
2026-12-06T17:18:36.455000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd REPORT RequestId: c3466e1b-f19e-4a18-8f12-07a796b39c61       Duration: 8843.53 ms       Billed Duration: 9213 ms        Memory Size: 128 MB     Max Memory Used: 91 MB     Init Duration: 369.03 ms
2026-12-06T17:19:09.029000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Using model: gemini-3.5-flash-lite
2026-12-06T17:19:11.162000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Gemini response: {"candidates": [{"content": {"parts": [{"text": "Hello! How can I help you today?"}], "role": "model"}, "finishReason": "STOP", "index": 0}], "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 9, "totalTokenCount": 11, "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 2}], "serviceTier": "standard"}, "modelVersion": "gemini-3.5-flash-lite", "responseId": "DZkVa4CuB9fNytMPsYPiuA0"}
2026-12-06T17:19:11.175000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd REPORT RequestId: 5c30e878-c3d4-45c9-a6a2-2c26860bdab8       Duration: 2145.16 ms       Billed Duration: 2146 ms        Memory Size: 128 MB     Max Memory Used: 91 MB
```

- 画面からの 1 回目の回答は、`parts` が 2 つ（`"LLM（"` と残り）に分かれていた。コードは text の parts をすべて連結するので、画面には全文が出た。`parts[0].text` だけを読むと、「LLM（」しか出ない。
- 画面からの 1 回目：`maxOutputTokens` は 512 だが、`candidatesTokenCount` は 515 と数えられた（finishReason は `MAX_TOKENS`）。ask.py の 3 回は 508。
- 画面からの 1 回目の Billed Duration（9213 ms）は、Duration（8843.53 ms）と Init Duration（369.03 ms）の和を切り上げた値。

## A1-5：戻したときの plan（`git restore` と model_id を戻したあと）

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place
  - destroy

Terraform will perform the following actions:

  # aws_iam_role_policy.chat_lambda_gemini_secret will be destroyed
  # (because aws_iam_role_policy.chat_lambda_gemini_secret is not in configuration)
  - resource "aws_iam_role_policy" "chat_lambda_gemini_secret" {
      - id          = "simplechat-chat-lambda-role:gemini-secret-read" -> null
      - name        = "gemini-secret-read" -> null
      - policy      = jsonencode(
            {
              - Statement = [
                  - {
                      - Action   = "secretsmanager:GetSecretValue"
                      - Effect   = "Allow"
                      - Resource = "arn:aws:secretsmanager:us-east-1:<ACCOUNT_ID>:secret:simplechat/gemini-api-key-mkOYQ1"
                    },
                ]
              - Version   = "2012-10-17"
            }
        ) -> null
      - role        = "simplechat-chat-lambda-role" -> null
        # (1 unchanged attribute hidden)
    }

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ last_modified                  = "2026-12-06T17:17:25.000+0000" -> (known after apply)
      ~ source_code_hash               = "lq+lfauR0IT61Zco1qGWo2wVtg3vKuhJsWJMQBjNNzM=" -> "97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM="
        tags                           = {}
        # (30 unchanged attributes hidden)

      ~ environment {
          ~ variables = {
              - "GEMINI_SECRET_ARN"       = "arn:aws:secretsmanager:us-east-1:<ACCOUNT_ID>:secret:simplechat/gemini-api-key-mkOYQ1" -> null
              ~ "MODEL_ID"                = "gemini-3.5-flash-lite" -> "us.amazon.nova-lite-v1:0"
                # (1 unchanged element hidden)
            }
        }

        # (3 unchanged blocks hidden)
    }

Plan: 0 to add, 1 to change, 1 to destroy.

Changes to Outputs:
  ~ model_id                   = "gemini-3.5-flash-lite" -> "us.amazon.nova-lite-v1:0"
```

## A1-5：apply と、戻ったことの確認

```text
Apply complete! Resources: 0 added, 1 changed, 1 destroyed.
```

画面から 1 問聞いて、回答が返った（ユーザーの報告）。そのあとのログ（`--filter-pattern '"Using model"' | tail -n 2`）：

```text
2026-12-06T17:19:51.864000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Using model: gemini-3.5-flash-lite
2026-12-06T17:25:02.089000+00:00 2026/12/06/[$LATEST]d75b4d48ba794c369e60ca8dbda99904 Using model: us.amazon.nova-lite-v1:0
```

- 戻したあとの呼び出しは、別のログストリーム（`d75b…`）に出た。コードが変わって、新しい実行環境で動いたため。
- シークレット `simplechat/gemini-api-key` は残してある（片付けで消す）。
