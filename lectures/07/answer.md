# 第7回 解答

> **要点**
>
> - 演習：simplechat を Terraform でデプロイした（plan は `36 to add`）。画面は HTTP 200 で答えたが、回答は 512 トークンで切れ、「LLM」を法学修士と取り違えていた。この失敗は、ログの stopReason と回答の中身でしか分からなかった。
> - 基礎・実装：月額は、通常時で約 $3.44（うち推論 $1.58、無料枠を引く前）。応答の指示（system）を足すと、出力トークンの中央値は 482.5 から 52.5 に、推論の月額は $0.31 に下がり、取り違えも直った。
> - 発展1：LLM の接続先を Gemini API に変えた。キーは Secrets Manager に置き、state にもコードにも入れなかった。回答が 2 つの `parts` に分かれて返り、`parts[0]` だけを読むと「LLM（」しか出ないことが分かった。
> - 発展2：エイリアスで Blue/Green を行った。切り戻しは、Terraform で 30.5 秒、CLI で 1.6 秒。CLI は、コードとのずれを残す。2-2 の Gemini CLI は 3 か所で止まったが、件数の足りない判断や、欠けた指示の推測があった。承認の根拠は、自分の測定だった。

## 演習

<!-- アカウント ID・メールアドレス・トークン・パスワード・画面の URL は書かないでください。`aws sts get-caller-identity` の `Arn` にはメールアドレスが含まれるので貼りません。plan は、problem.md の STEP 3 の手順 5 のコマンド（`terraform show -no-color day7.tfplan | sed ...`）の結果から貼ります。終わらなかった STEP は、空欄のままでかまいません。 -->

- STEP 3 の plan の最後の行：`Plan: 36 to add, 0 to change, 0 to destroy.`
  - 作成（add）だけで、変更と削除は 0 件だった。36 件は、アプリのリソース 34 件と、画面ファイル（`assets/` の js と css）2 件の合計。
  - `aws_cloudfront_distribution.website`、`aws_cognito_user_pool.chatbot`、`aws_cognito_user.allowed[0]`、`aws_lambda_function.chat` が作られる。
  - `aws_iam_role_policy.chat_lambda_bedrock` で Lambda に許す操作は、`bedrock:InvokeModel` と `bedrock:InvokeModelWithResponseStream`（対象は `"*"`）。もう一つ、共有の Bedrock のロールを引き受ける `sts:AssumeRole` も許す。
- STEP 3 の plan のうち、`aws_lambda_function.chat` のブロック（`# aws_lambda_function.chat will be created` の行から、対応する `}` まで）：

```text
  # aws_lambda_function.chat will be created
  + resource "aws_lambda_function" "chat" {
      + architectures                  = (known after apply)
      + arn                            = (known after apply)
      + code_sha256                    = (known after apply)
      + filename                       = "./.build/chat_lambda.zip"
      + function_name                  = "simplechat-chat"
      + handler                        = "index.lambda_handler"
      + id                             = (known after apply)
      + invoke_arn                     = (known after apply)
      + last_modified                  = (known after apply)
      + memory_size                    = 128
      + package_type                   = "Zip"
      + publish                        = false
      + qualified_arn                  = (known after apply)
      + qualified_invoke_arn           = (known after apply)
      + region                         = "us-east-1"
      + reserved_concurrent_executions = -1
      + response_streaming_invoke_arn  = (known after apply)
      + role                           = (known after apply)
      + runtime                        = "python3.14"
      + signing_job_arn                = (known after apply)
      + signing_profile_version_arn    = (known after apply)
      + skip_destroy                   = false
      + source_code_hash               = "97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM="
      + source_code_size               = (known after apply)
      + tags_all                       = {
          + "Environment" = "Dev"
          + "ManagedBy"   = "Terraform"
          + "Project"     = "simplechat"
        }
      + timeout                        = 30
      + version                        = (known after apply)

      + environment {
          + variables = {
              + "MODEL_ID"                = "us.amazon.nova-lite-v1:0"
              + "SHARED_BEDROCK_ROLE_ARN" = "arn:aws:iam::<ACCOUNT_ID>:role/simplechat-shared-bedrock"
            }
        }

      + ephemeral_storage (known after apply)

      + logging_config (known after apply)

      + tracing_config (known after apply)
    }
```

- STEP 4 の apply の最後の行：`Apply complete!` の行は、画面に残っていなかった。
  - 代わりに、`terraform state list | grep -vc '^data\.'` で、state にあるリソース（data を除く）を数えた。36 件で、STEP 3 の plan の `36 to add` と同じだった。
  - STEP 5 で、画面のログインと回答、API の 401 も確かめた。
- STEP 4 の `cloudfront_distribution_id`：`E3VTPCQFEBGW2M`
- STEP 5 のログイン前の API の結果（`curl` の 1 行目）：`HTTP/2 401`
  - トークンの無い要求は、API Gateway の Cognito の認証で止まった。Lambda は呼ばれないので、Lambda のログにも出ない。
- STEP 5 の Lambda のログ（STEP 5 の手順 7 のコマンドで表示された行）：

```text
2026-12-06T15:37:00.387000+00:00 2026/12/06/[$LATEST]d9c6aeca96d345d3ad0587a53cd9dc15 Using model: us.amazon.nova-lite-v1:0
2026-12-06T15:37:03.232000+00:00 2026/12/06/[$LATEST]d9c6aeca96d345d3ad0587a53cd9dc15 Bedrock response: {"output": {"message": {"content": [{"text": "こんにちは！「LLM 講座」について詳しく説明しますね。\n\nLLM とは「Master of Laws」のことで、法学の修士号を指します。この講座は、法律の分野でさらなる専門知識を深めたい人向けのプログラムです。以下に、LLM 講座の一般的な特徴や内容をいくつか紹介します。\n\n### 特徴\n\n1. **専門分野の選択**：\n   LLM 講座では、多くの場合、特定の法律分野を選択することができます。例えば、国際法、知的財産法、ビジネス法、環境法など、様々な選択肢があります。\n\n2. **学習形態**：\n   - **フルタイム**：通常1〜2年で修了する集中的なコース。\n   - **パートタイム**：仕事や他の責任を抱えながら学ぶための夜間や週末のコース。\n\n3. **英語圏での提供**：\n   多くの LLM 講座は英語で提供され、特に米国や英国、オーストラリアなどの英語圏の大学で人気があります。\n\n### カリキュラム\n\nLLM 講座のカリキュラムは、選択した専門分野に応じて異なりますが、一般的には以下のような内容が含まれます。\n\n1. **コア科目**：\n   - 法理論\n   - 憲法\n   - 民法\n   - 刑法\n\n2. **選択科目**：\n   - 国際商事法\n   - 人権法\n   - デジタルプライバシー法\n   - 環境法\n\n3. **実務経験**：\n   - 法廷実習\n   - クリニック\n   - インターンシップ\n\n### 受講資格\n\n- **学士号**：多くの LLM プログラムでは、法学の学士号（LL.B.）または同等の資格が必要です。\n- **英語能力**：英語で学ぶプログラムでは、TOEFL や IELTS などの英語能力試験スコアが必要になる場合があります。\n\n### キャリアへの影響\n\nLLM 修了後、多くの卒業生は、法律事務所、企業法務部門、政府機関、非政府組織（NGO）などで法律専門家として働きます。また、更に高い専門性を目指して、法曹養成機関や研究機関でのキャ"}], "role": "assistant"}}, "stopReason": "max_tokens", "usage": {"inputTokens": 6, "outputTokens": 512, "totalTokens": 518, "cacheReadInputTokenCount": 0, "cacheWriteInputTokenCount": 0}}
2026-12-06T15:37:03.248000+00:00 2026/12/06/[$LATEST]d9c6aeca96d345d3ad0587a53cd9dc15 REPORT RequestId: 57160b4e-1778-40f1-98aa-b97636998725       Duration: 4583.77 ms       Billed Duration: 4917 ms        Memory Size: 128 MB     Max Memory Used: 90 MB     Init Duration: 332.79 ms
```

- 気づき・疑問：
  - **回答は HTTP 200 で返ったが、途中で切れていて、質問の「LLM」も取り違えていた。**
    - `stopReason` は `max_tokens` で、出力は上限の 512 トークンちょうどだった。回答は「研究機関でのキャ」で終わっている。
    - モデルは「LLM」を、大規模言語モデルではなく、法学の修士（Master of Laws）と読んだ。
    - 画面にはエラーが出ないので、ログの `stopReason` と回答の中身を見ないと気づけない。宿題の実装で、応答の指示を足して確かめる。
  - **起動にかかった時間も、課金の対象になっていた。** Billed Duration の 4917 ms は、Duration（4583.77 ms）と Init Duration（332.79 ms）の和を、ミリ秒に切り上げた値になっている。
  - **1 回の 4.6 秒のうち、Bedrock の応答を待っていたのは約 2.8 秒だった。**
    - `Using model:` の行から `Bedrock response:` の行までが約 2.8 秒。
    - 残りの約 1.7 秒は、その前にかかった。コードの順番から見て、主に初回の Bedrock クライアントの作成と考えられる。
    - メモリは 128 MB のうち 90 MB を使っていた。
  - **plan の `<= read` の行は、リソースの変更ではなかった。**
    - `data.aws_iam_policy_document.website_bucket` は、S3 のバケットポリシーの条件に CloudFront の ARN を使う。そのため、ARN が決まる apply のときに読まれる。
    - 件数（36）には入らない。
  - **Lambda に許している Bedrock の権限は、必要より広い。**
    - 対象（Resource）が `"*"` なので、どのモデルでも呼べる。
    - `index.py` はストリーミングを使わないのに、`bedrock:InvokeModelWithResponseStream` も許している。
    - 対象を Nova Lite と、その推論プロファイルに絞れる。

## 宿題

<!-- 基礎・実装・発展1・発展2の順に進め、できたところまで書いて提出します。 -->

- どこまで進んだか：発展2（基礎・実装・発展1・発展2 のすべて）
- やったこと：すべて 2026-12-07 に、Codespaces で行った。
  - 演習の STEP 5 までを終えた。
  - 基礎：動作・公開範囲・構成・月額試算を記録した。材料は 5 つ。STEP 3 の plan、STEP 5 のログ、`ask.py` の測定、公開範囲の確認（S3・偽のトークン・サインアップ）、AWS の料金ページ。
  - 実装：`index.py` に応答の指示（system）を足し、同じ質問で前後を比べてから、元に戻した。
  - 発展1：LLM の接続先を Gemini API に変え、API キーを Secrets Manager で渡した。わざと失敗させる試しを 3 つ行い、最後に元に戻した。
  - 発展2：2-1 で、エイリアスによる Blue/Green を自分で行った（カナリア、切り替え、切り戻し、CLI で変えたときのずれ）。2-2 で、同じ流れを Gemini CLI に行わせ、3 か所で承認した。
- 基礎の記録（動作・公開範囲・構成・月額試算。実装・発展1・発展2 は下の欄に書きます）：
  - **動作**：2026-12-07 0:37（日本時間）に、画面から質問を 1 つ送った。ログで確かめたことは次のとおり。
    - 使ったモデル：`us.amazon.nova-lite-v1:0`。自分のアカウントの Bedrock で答えた。共有の Bedrock には切り替わっていない（直近 12 時間のログに、`Switching` と `cannot use Bedrock` の行が無い）。
    - トークン数：入力 6、出力 512。出力は上限（`maxTokens` の 512）に達して止まった（stopReason は max_tokens）。
    - 実行時間：Duration は 4,583.77 ms。このうち、Bedrock の応答を待った時間は約 2.8 秒だった。
    - 起動の時間：初回の起動（コールドスタート）で、Init Duration の 332.79 ms が加わった。課金される時間（Billed Duration）は 4,917 ms。
    - メモリ：割り当ての 128 MB のうち、90 MB を使った。
    - 実装の前に、`ask.py` で 5 問 × 2 回と、2 往復の会話を測った（2026-12-07 1:48、[results/basic.md](results/basic.md)）。
      - 10 回とも、エラーは 0 件。Duration の中央値は 3,062.7 ms（コールドスタートを除く）。
      - 512 トークンで切れたのは、10 回のうち 5 回。「LLM 講座について教えて」は、2 回とも法学修士と取り違えた。
      - 短い回答（Hello、50 トークン）は 0.54 秒、512 トークンの回答は 3.0〜4.5 秒だった。時間は、出力の長さでほぼ決まる。
      - 最初の 1 回は、Init Duration（340.3 ms）とは別に、ハンドラーの中で約 2.1 秒長くかかった（2 回目の Hello との差）。
      - 2 往復目の入力は 535 トークン（1 往復目は 6）。1 往復目の出力が、そのまま次の入力に入る。
  - **公開範囲**：STEP 3 の plan と、Terraform のコードで確かめた。

    | 対象 | 使える人 | 決めている設定 |
    |---|---|---|
    | 画面の URL（CloudFront） | URL を知っている人は、誰でも開ける。ただし、出るのはログイン画面まで | CloudFront は公開。HTTP は HTTPS に転送する |
    | 画面ファイル（S3） | 直接は、誰も読めない。CloudFront を通してだけ配る | 一般公開を止める 4 項目が、すべて true。バケットポリシーは、このディストリビューション（`AWS:SourceArn`）の CloudFront にだけ、`s3:GetObject` を許す |
    | API（`POST /chat`） | ログインした利用者だけ。トークンの無い要求には、API Gateway が 401 を返す。Lambda は呼ばれない | メソッドの認証は `COGNITO_USER_POOLS`（`Authorization` ヘッダーの ID トークンを確かめる）。確かめた結果は 300 秒キャッシュする |
    | サインアップ | 誰もできない。利用者を作れるのは管理者（Terraform）だけ。ログインできるのは、`allowed_emails` の 1 件だけ | Cognito の `allow_admin_create_user_only = true`。画面にも Create Account のタブが無い（`hideSignUp`） |
    | Lambda を直接呼ぶ | このアカウントの AWS の権限を持つ人だけ（演習では自分だけ） | API Gateway からの呼び出しは、`aws_lambda_permission` で、この API の `POST /chat` にだけ許す |

    - 許可していない人が使えないことを、Codespaces で実際に確かめた（2026-12-07）。
      - S3 を直接読むと 403。
      - トークン無しの API は 401（STEP 5）。偽のトークンでも 401。
      - `aws cognito-idp sign-up` は、`NotAuthorizedException`（SignUp is not permitted for this user pool）で断られた。
      - 許可した自分は、画面からログインして回答を受け取れた（STEP 5）。
    - ログインしないとできないこと：質問を送ること（API の呼び出し）。画面は開けるが、ログイン画面から先に進めない。
    - 気をつける点：画面ファイルと `config.js`（API の URL や Cognito の ID）は、誰でも読める。CORS は `*` で、どのサイトのページからでも API を呼べる形になっている。ただし、トークンが無ければ 401 になる。
  - **構成**：「演習で作るアプリ」の表の役割ごとに、plan で作られた 36 件を分けた。名前は `terraform state list` と同じ。state list には、このほかに data が 8 件出る。

    | 役割 | AWS のサービス | リソース | 件数 |
    |---|---|---|---:|
    | 画面の配信（CDN） | CloudFront | `aws_cloudfront_distribution.website`、`aws_cloudfront_origin_access_control.website`（S3 を読むための署名の設定） | 2 |
    | 画面ファイルの保存 | S3 | バケット（`aws_s3_bucket.website`）と、その公開の禁止・ポリシー・CORS。画面ファイル（`aws_s3_object` の `index_html`・`config_js`・`frontend` の 2 件） | 8 |
    | 利用者の認証 | Cognito | `aws_cognito_user_pool.chatbot`、`aws_cognito_user_pool_client.chatbot`、`aws_cognito_user.allowed[0]` | 3 |
    | API の入口 | API Gateway | REST API・リソース `/chat`・認可（Cognito）・`POST` と `OPTIONS` のメソッドと連携（`OPTIONS` は CORS の事前確認）・4XX と 5XX の応答・デプロイ・ステージ `prod` | 17 |
    | アプリの処理 | Lambda | `aws_lambda_function.chat`、`aws_lambda_permission.api_gateway`、実行ロール（`aws_iam_role.chat_lambda`）と、ログを書く権限（`aws_iam_role_policy_attachment.chat_lambda_basic`） | 4 |
    | 回答の生成 | Bedrock | `aws_iam_role_policy.chat_lambda_bedrock`（呼び出す権限）。モデルは Lambda の環境変数 `MODEL_ID` で指定する。Bedrock 自体は、Terraform で作るものではない | 1 |
    | ログ | CloudWatch Logs | `aws_cloudwatch_log_group.chat_lambda`（保持は 7 日） | 1 |

  - **月額試算**（推論）
    - 前提：利用者 100 人 × 1 日 10 回 × 20 日 ＝ 月 20,000 回（problem.md の例）。1 回のトークン数には、実装の前の測定（`ask.py`）の平均を使う。
    - 単価：Nova Lite は、100 万トークンあたり、入力 $0.06、出力 $0.24（講義資料 p.95、2026-11-25 時点）。
    - 計算（通常時）：20,000 ×（7.6 × $0.06 ＋ 326.9 × $0.24）÷ 1,000,000 ＝ $1.58。

      | 場合 | 1 回の入力（トークン） | 1 回の出力（トークン） | 回数（月） | 推論の月額（USD） |
      |---|---:|---:|---:|---:|
      | 通常時（5 問 × 2 回の平均。履歴なし） | 7.6 | 326.9 | 20,000 | 1.58 |
      | 毎回、出力が上限に達する（STEP 5 と同じ） | 6 | 512 | 20,000 | 2.46 |
      | 2 往復の会話（history の 2 回の平均） | 270.5 | 379.5 | 20,000 | 2.15 |
      | 長い会話（講義資料の仮定） | 2,000 | 500 | 20,000 | 4.80 |
      | 急増時（利用が 10 倍で、長い会話） | 2,000 | 500 | 200,000 | 48.00 |

    - 履歴が無いときは、費用の 99% 以上が出力の分だった。出力の上限（512 トークン）が、1 回の費用の上限（約 $0.000123）を決めている。
    - 会話を続けると、それまでの会話が入力に入る。2 往復目の入力は 535 トークンで、1 往復目の 6 トークンから 529 増えた。長い会話では、入力の費用が出力に近づく（講義資料の仮定では、入力と出力が $2.40 ずつ）。
  - **月額試算**（推論以外も含める。無料枠を引く前）
    - 単価は us-east-1 の値。2026-12-07 に、AWS の料金ページと、公式の Price List（JSON）で確かめた。

      | 課金の対象 | 通常時の利用量 | 通常時（USD） | 急増時（USD） | 単価 |
      |---|---|---:|---:|---|
      | Bedrock（Nova Lite） | 20,000 回（入力 7.6、出力 326.9 トークン） | 1.58 | 48.00 | 入力 $0.06、出力 $0.24（100 万トークン） |
      | Lambda | 20,000 回 × 2.6 秒 × 0.125 GB ＝ 6,500 GB 秒 | 0.11 | 1.54 | $0.20（100 万回）、$0.0000166667（GB 秒） |
      | API Gateway（REST） | 40,000 回（POST と、CORS の事前確認の OPTIONS） | 0.14 | 1.40 | $3.50（100 万回） |
      | CloudFront | 画面の表示 2,000 回 × 約 300 KB（約 0.6 GB）、10,000 リクエスト | 0.08 | 0.80 | 日本向け。転送 $0.114（GB）、HTTPS $0.012（1 万件） |
      | S3 | 保存 約 1 MB、GET 約 4,000 回 | 0.00 | 0.02 | 保存 $0.023（GB 月）、GET $0.0004（1,000 件） |
      | CloudWatch Logs | 20,000 回 × 約 3 KB ＝ 約 0.06 GB | 0.03 | 0.80 | 取り込み $0.50（GB） |
      | Cognito（Essentials） | 100 MAU（月間アクティブユーザー） | 1.50 | 15.00 | $0.015（MAU） |
      | 合計 | | 3.44 | 67.56 | |

    - 通常時の前提
      - Lambda の 2.6 秒は、測った 10 回の Duration の平均（2,606.7 ms）。2025-08-01 から、Init の時間も Billed Duration に入る。
      - API Gateway の回数は、質問の 2 倍にした。ブラウザは POST の前に、CORS の事前確認（OPTIONS）を送る。応答に `Access-Control-Max-Age` が無いので、事前確認の結果は、ほとんど使い回されない。
      - CloudFront：利用者が 1 日に 1 回画面を開き、1 回に約 300 KB（圧縮後）を受け取ると仮定した。画面ファイルの大きさは測っていない。利用者は日本にいるので、日本向けの単価を使った。
      - ログ：1 回あたり約 3 KB と見積もった。`index.py` は、質問、会話全体のリクエスト、応答の全体を、それぞれ 1 行ずつ書くため。
      - Cognito：`describe-user-pool` で、区分（`UserPoolTier`）が `ESSENTIALS` であることを確かめた。Lite なら $0.0055（MAU）で $0.55 になる。
    - 急増時の前提：利用者 1,000 人で月 200,000 回。長い会話（入力 2,000・出力 500 トークン）で、Lambda は 1 回 3.6 秒（512 トークンの回答の平均）、ログは 1 回 8 KB、画面の表示は 20,000 回。
    - 通常時は、推論（$1.58）と推論以外（$1.86）が同じくらいだった。推論以外でいちばん大きいのは Cognito（$1.50）。急増時は、推論が 7 割を占める。
    - 無料枠の条件（別に確かめた）
      - 期限なしで常に無料：Lambda（月 100 万回・40 万 GB 秒）、CloudFront（月 1 TB・1,000 万リクエスト）、CloudWatch Logs（5 GB）、Cognito（Lite と Essentials は 10,000 MAU）。通常時は、この 4 つが 0 円になり、残りは約 $1.72（Bedrock・API Gateway・S3）。
      - API Gateway の月 100 万回は、2025-07-15 より前に作ったアカウントの、最初の 12 か月だけ。Bedrock・S3・Secrets Manager には、常時無料の枠が無い。
      - AWS Organizations では、無料枠は組織で 1 アカウント分で、使用量は組織全体で合算される。演習のアカウントは IAM Identity Center でログインする組織のメンバーと考えられるので、無料枠は当てにできない。
    - 発展1 で使うシークレット（Secrets Manager）は、置いている間、1 件あたり月 $0.40 かかる。
  - **失敗した場所**（講義資料 p.105 の到達目標）
    - 回答が途中で切れ、「LLM」を取り違えた。失敗したのは、Lambda が Bedrock を呼んだところ（モデルの出力）。HTTP は 200 で、画面にもエラーは出ない。ログの stopReason（max_tokens）と、回答の中身で分かった。
    - ログインしない要求は、API Gateway の Cognito の認証で止まり（401）、Lambda には届かない。そのため、Lambda のログにも出ない。
- AI ツールを使った箇所と、自分で確かめた範囲：
  - Claude Code（Opus 5.5）を使った箇所：
    - 作ったもの：宿題の手順書（`experiment.md`）、パッチ 3 つ、測定スクリプト（`ask.py`・`gemini_probe.py`）、伏せ字のフィルタ（`mask.sh`）。
    - 読み取りと計算：plan とログの読み取りと要約、月額の計算と、料金ページでの単価の確認。
    - 書いたもの：answer.md の文。
    - plan の件数の照合：期待と照らしてから apply した。
    - 2-2 の承認表との照合。
  - Gemini CLI を使った箇所：2-2 の作業（Green の変更、plan、apply、カナリアの確認、切り戻し）。
  - 自分で行ったこと・確かめたこと：
    - Codespaces でのコマンドの実行（すべて）と、plan と apply の結果の確認。
    - ブラウザでの操作（ログイン、パスワードの変更、質問、「会話をクリア」をしてからの確認）。
    - 2-1 の判断（切り替え、切り戻し、CLI のずれをどちらにそろえるか）。
    - 2-2 の 3 か所の承認と、承認の前の自分の測定（`ask.py`）。
- 気づき・疑問：
  - **HTTP 200 でも、失敗していることがある。** 回答が途中で切れても、意味を取り違えても、画面にエラーは出ない。ログの stopReason と回答の中身を見ないと、気づけない（基礎・実装）。
  - **plan の差分は、コードの中身だけで決まっていた。** `index.py` を戻すと、`source_code_hash` が 1 文字も違わずに元の値に戻った。差分が無ければ、実物も変わらない（実装）。
  - **会話の履歴が、比べる結果を変えた。** 画面は、それまでの会話を毎回送る。戻したあとの回答が、直前の回答に引きずられた。前後を比べるときは、履歴を消すか、`ask.py` のように履歴なしで送る（実装）。
  - **文書どおりに書くと壊れる箇所と、文書に無いのに通る動きがあった。** problem.md の表の `parts[0].text` だけでは、2 つに分かれた回答の先頭しか出ない。逆に、仕様に無い役割 `assistant` は断られなかった。仕様と実物の両方を、最小の要求で確かめる必要がある（発展1）。
  - **速い切り戻しと、記録の残る切り戻しは別のもの。** CLI は 1.6 秒で戻せるが、コードとずれる。Terraform は 30.5 秒かかるが、plan と記録が残る。切り戻した直後は、古い版がコールドスタートになった（発展2）。
  - **疑問：2-2 の AI に、どこまでの権限を渡すべきか。** 今回は、自分と同じ AWS の権限で動かした。本番なら、plan だけを作れる権限と、apply できる専用の ID を分け、apply は承認を通す仕組みにするべきか（講義資料 p.79）。

### 実装 の記録

<!-- 実装まで進んだら書きます。 -->

- 変更したところと理由：`simplechat/lambda/index.py` の `request_payload` に、応答の指示（`"system"`）を足した。変えたのは、この 1 か所（`lectures/07/patches/impl-system-prompt.patch`）。
  - 指示の文：「あなたは、AI エンジニアリングの講座の受講者を手伝うアシスタントです。LLM は大規模言語モデル（Large Language Model）のことです。日本語で、3 文以内で、要点だけを答えてください。」
  - 理由 1：「LLM」を法学修士と取り違えた。STEP 5 と、基礎の測定の 2 回の、合わせて 3 回とも。
  - 理由 2：制限の無い質問の回答が、10 回のうち 5 回、512 トークンで切れた。
  - 理由 3：出力の単価は入力の 4 倍で、推論の費用の 99% 以上が出力の分だった。回答を短くすれば、費用も下がる。
- plan の差分（最後の行と、変わるリソース）：`Plan: 0 to add, 1 to change, 0 to destroy.`
  - 変わるのは `aws_lambda_function.chat` だけ（update in-place）。値が変わるのは `source_code_hash` だけで、`97za2F2…` が `IYeNkx43…` になった。zip の中身（`index.py`）が変わったため。
  - `last_modified` は、apply のあとに決まる値として表示された。環境変数（`MODEL_ID`）は変わらない。
- 変更の前後の結果（同じ質問での違い）：apply は `Apply complete! Resources: 0 added, 1 changed, 0 destroyed.`。同じ 5 問を 2 回ずつ（`ask.py`）、変更の前と後で比べた（[results/impl.md](results/impl.md)）。

  | | 変更の前 | 変更の後 |
  |---|---:|---:|
  | 出力トークン（中央値） | 482.5 | 52.5 |
  | 出力トークン（平均） | 326.9 | 48.4 |
  | 入力トークン（平均） | 7.6 | 66.6 |
  | 512 トークンで切れた回数 | 5/10 | 0/10 |
  | Duration の中央値（ms、コールドスタートを除く） | 3,062.7 | 662.0 |
  | 「LLM 講座」を大規模言語モデルとして答えた回数 | 0/2 | 2/2 |
  | 推論の月額（20,000 回、USD） | 1.58 | 0.31 |

  - 画面で「LLM講座について」と送ると、「LLM講座は、大規模言語モデルの仕組みや応用技術を学ぶものです。自然言語処理や機械学習の基礎が中心です。実践的なプログラミングも含まれています。」と、3 文で答えた。変更の前（STEP 5）は、法学修士として答え、512 トークンで切れていた。
  - 英語の「Hello」にも、日本語で答えた（13 トークン）。変更の前は、英語で 50 トークンだった。
  - 入力トークンは、5 問とも 59 ずつ増えた。足した指示の長さが 59 トークンで、毎回の入力に加わる。それでも出力が 85% 減ったので、推論の月額は 80% 下がった。
  - 応答が速くなった。Duration は、出力トークンの数でほぼ決まるため。
  - 2 往復の会話では、2 往復目の入力が 535 トークンから 130 トークンに減った。1 往復目の回答が短くなったため。
  - 失ったものもある。回答は 3 文になり、詳しさが減った。手順や例が要る質問には、3 文では足りないかもしれない。
- 戻し方と、戻した結果：
  - 戻し方：リポジトリのルートで `git restore simplechat/lambda/index.py` を実行し、パッチを外した。そのあと、plan と apply をした。`terraform.tfvars` は変えていないので、戻すのはこの 1 ファイルだけ。
  - plan は `Plan: 0 to add, 1 to change, 0 to destroy.` だった。`source_code_hash` は、`IYeNkx43…` から `97za2F2…` に戻った。この値は STEP 3 の plan と 1 文字も違わない。同じコードからは同じ zip が作られるので、Terraform の差分は、コードの中身だけで決まる。
  - 戻した結果：画面で「LLM講座について」を送ると、指示を足す前と同じく、長い回答が返った。
    - ただし今回は、「LLM（Large Language Model）講座は、大規模言語モデルの仕組み、応用技術、および実践的なプログラミングスキルを学ぶための教育プログラムです。」と、大規模言語モデルとして答えた。
    - 画面は、質問のたびに、それまでのやりとりを全部 `conversationHistory` として送る（`App.jsx`）。直前の、指示ありの回答が、履歴に残っていた可能性が高い。
    - 回答の最初の文が、直前の回答と同じ 3 つ（仕組み、応用技術、実践的なプログラミング）を並べていることも、その手がかりになる。
    - 画面で前後を比べるときは、「会話をクリア」で履歴を消してから送る必要がある。`ask.py` は毎回、履歴なしで送るので、この影響を受けない。
    - 履歴なしの `ask.py`（5 問 × 1 回）では、元の動きに戻っていた。「LLM 講座について教えて」は、また法学修士と取り違えた。512 トークンで切れたのは 5 回のうち 3 回で、Hello には英語で答えた（入力 1 トークン）。同じコードでも、履歴が無ければ取り違えが戻ったので、画面の正しい回答は、履歴のおかげだったと言える。

### 発展1 の記録

<!-- 発展1 まで進んだら書きます。API キーは書きません。 -->

- 接続先と、使ったモデル：Gemini API の generateContent（`https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent`）。モデルは `gemini-3.5-flash-lite` で、応答の `modelVersion` も同じだった。
- API の仕様（認証・リクエストとレスポンスの形）：Bedrock とは、認証・役割の名前・入れ物の名前が違う。

  | 項目 | Bedrock（Nova、元のコード） | Gemini API |
  |---|---|---|
  | 認証 | Lambda の実行ロール（IAM） | ヘッダー `x-goog-api-key` に API キー |
  | 会話 | `messages`。役割は `user`・`assistant` | `contents`。役割は `user`・`model` |
  | 本文 | `"content": [{"text": …}]` | `"parts": [{"text": …}]` |
  | 生成の設定 | `inferenceConfig`（`maxTokens` など） | `generationConfig`（`maxOutputTokens` など）。思考の深さは `thinkingConfig.thinkingLevel` |
  | 回答 | `output.message.content[0].text` | `candidates[0].content.parts[*].text`（思考の部分は除く） |
  | 止まった理由 | `stopReason`（`end_turn`・`max_tokens`） | `finishReason`（`STOP`・`MAX_TOKENS` など） |
  | トークン数 | `usage`（`inputTokens`・`outputTokens`） | `usageMetadata`（`promptTokenCount`・`candidatesTokenCount`・`totalTokenCount`。思考があれば `thoughtsTokenCount`） |
  | エラー | 例外（`ClientError` のコード） | HTTP の状態コードと、`error.code`・`error.status`・`error.message`。キーの誤りは `details` の `reason` に出る |

  - Gemini 3 の Flash と Flash-Lite は、思考を完全には止められない。そこで、`thinkingLevel` に `minimal` を指定した（ctx7 で公式の文書を確かめた）。直接送った試しでは、指定なしと `minimal` のどちらも、思考のトークンは出なかった。
- API キーの渡し方：Secrets Manager に置き、Lambda が実行のときに読む。キーは、Terraform の state にも、コードにも、Git にも入れない。
  - 保存：Codespaces secret の `GEMINI_API_KEY` を、AWS CLI で保存した（`aws secretsmanager create-secret --name simplechat/gemini-api-key --secret-string "$GEMINI_API_KEY"`）。Terraform を通さないので、state にキーが残らない。
  - Terraform：`data "aws_secretsmanager_secret"` で、名前から ARN などの情報だけを読む。Lambda の環境変数には、キーではなく ARN を渡す（`GEMINI_SECRET_ARN`）。
  - 権限：Lambda の実行ロールに、このシークレットだけを読む権限（`secretsmanager:GetSecretValue`、対象はこのシークレットの ARN）を、別の `aws_iam_role_policy` として付けた。
  - Lambda：最初の呼び出しのときに `get_secret_value` でキーを読み、グローバル変数に入れて使い回す。読めたときだけ使い回し、キーはログに書かない。キーを送るのは、Gemini API へのヘッダー `x-goog-api-key` だけ。
  - 費用と片付け：シークレットは、置いている間、月 $0.40。Terraform の管理の外なので、片付けで `delete-secret` を使って消す。
  - plan は `Plan: 1 to add, 1 to change, 0 to destroy.` だった。
    - add：IAM ポリシー `gemini-secret-read`。対象（Resource）は、作ったシークレット 1 つの ARN だけ。
    - change：Lambda。`source_code_hash` が変わり、環境変数に `GEMINI_SECRET_ARN`（ARN）が足され、`MODEL_ID` が `gemini-3.5-flash-lite` になった。
    - 出力の `model_id` も変わる。plan の画面にも state にも、キーの値は出ない。
- 観測した失敗と、その原因・修正の根拠：
  - **意図した失敗**：Lambda につなぐ前に、Codespaces から Gemini API に直接、わざと誤った要求を 3 つ送った（`gemini_probe.py`、[results/adv1.md](results/adv1.md)）。

    | 試したこと（変えた 1 点） | 期待 | 実際（根拠） | 分かったこと |
    |---|---|---|---|
    | モデル名を、無い名前にした | 404 | 404 `NOT_FOUND`（`models/gemini-0.0-no-such-model is not found for API version v1beta …`） | 接続先（URL のモデル名）の誤りは 404 で分かる |
    | API キーを、無効な値にした | 401・403 ではなく 400 | 400 `INVALID_ARGUMENT`（`API key not valid.`、reason は `API_KEY_INVALID`） | 認証の誤りでも 401・403 にならない。状態コードだけでなく、`error.status` と `reason` を見る |
    | 役割に `assistant` を使った | 400 | **200**。答えが返った（`promptTokenCount` が 14 で、3 つの発言がすべて入力に入った） | 仕様の役割は `user`・`model` だが、`assistant` も断られない。この受け入れは仕様に無く、変わるかもしれないので、コードは仕様どおり `model` に変えて送る |

  - **意図せず見つかった落とし穴**（失敗にはならなかった）：画面からの 1 回目の応答は、回答が 2 つの `parts`（`"LLM（"` と残りの全部）に分かれていた。
    - problem.md の表のとおり `candidates[0].content.parts[0].text` だけを読むと、画面には「LLM（」しか出ない。HTTP は 200 なので、エラーにもならない。
    - パッチは、text の parts を（思考の部分を除いて）すべて連結していたので、全文が出た。
    - 根拠は、Lambda のログの `Gemini response:` の行（`"parts": [{"text": "LLM（"}, {"text": "大規模言語モデル…"}]`）。
  - **意図せず起きた失敗**：Lambda から呼んだときは無かった（エラー 0 件、429 も無し）。
- 動作の結果（Lambda のログなど）：apply は `Apply complete! Resources: 1 added, 1 changed, 0 destroyed.`。画面でも `ask.py` でも、エラーなく答えた（[results/adv1.md](results/adv1.md)）。
  - 画面（「会話をクリア」のあとに「LLM講座について」）：「LLM（大規模言語モデル：Large Language Model）講座は、ChatGPTやClaudeなどの生成AIの基盤となる技術を学び、ビジネスや開発に活かすためのプログラムです。」と答えた。指示を足していないのに、大規模言語モデルとして答えた。取り違えは、Nova Lite の癖だった。
  - Lambda のログ（画面からの 1 回目。回答の文の途中は「…」で省いた。全文は results にある）：

    ```text
    2026-12-06T17:18:27.611000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Using model: gemini-3.5-flash-lite
    2026-12-06T17:18:36.435000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd Gemini response: {"candidates": [{"content": {"parts": [{"text": "LLM（"}, {"text": "大規模言語モデル：Large Language Model）講座は、…、ユ"}], "role": "model"}, "finishReason": "MAX_TOKENS", "index": 0}], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 515, "totalTokenCount": 520, "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 5}], "serviceTier": "standard"}, "modelVersion": "gemini-3.5-flash-lite", "responseId": "5pgVa_61Dt7i0_gP_YaZyQo"}
    2026-12-06T17:18:36.455000+00:00 2026/12/06/[$LATEST]59ffeda8a85948119feaa4576fe09fbd REPORT RequestId: c3466e1b-f19e-4a18-8f12-07a796b39c61       Duration: 8843.53 ms       Billed Duration: 9213 ms        Memory Size: 128 MB     Max Memory Used: 91 MB     Init Duration: 369.03 ms
    ```

  - 同じ 5 問を、Nova Lite（実装の前）と比べた。

    | | Nova Lite（10 回） | Gemini（5 回） |
    |---|---:|---:|
    | エラー | 0 | 0 |
    | 出力トークン（中央値） | 482.5 | 508 |
    | 上限で切れた回数 | 5/10 | 3/5 |
    | Duration の中央値（ms、コールドスタートを除く） | 3,062.7 | 3,139.0 |
    | Hello の Duration（ms） | 537.8 | 2,145.2 |
    | 「LLM 講座」を大規模言語モデルとして答えた回数 | 0/2 | 1/1 |

  - Duration の中央値は、ほぼ同じだった。ただし、短い回答ほど差が大きい。Hello は、Nova Lite の約 4 倍の 2.1 秒かかった。Lambda から、AWS の外の Google の API を呼ぶためと考えられる。
  - Gemini も、出力の上限（`maxOutputTokens` 512）で切れた（finishReason が `MAX_TOKENS`）。上限 512 に対して、出力のトークン数は 508〜515 と数えられた。
  - 画面からの 1 回目は 8.84 秒かかった。この時間には、コールドスタート（Init 369 ms）、Secrets Manager からのキーの読み出し、515 トークンの生成が入っている。読み出しだけの時間は、ログからは分けられなかった。
- 元に戻した結果（発展2 に進む場合。plan の最後の行と、ログの `Using model:`）：
  - 戻し方：リポジトリのルートで `git restore simplechat/lambda/index.py simplechat/terraform/lambda.tf` を実行した。`terraform.tfvars` の `model_id` も `"us.amazon.nova-lite-v1:0"` に書き直した。
  - plan の最後の行：`Plan: 0 to add, 1 to change, 1 to destroy.`
    - destroy は、IAM ポリシー `gemini-secret-read`（`because … is not in configuration`）。
    - change は Lambda。`source_code_hash` が `97za2F2…`（元の値）に戻り、`GEMINI_SECRET_ARN` が消え、`MODEL_ID` が `us.amazon.nova-lite-v1:0` に戻った。
  - apply は `Apply complete! Resources: 0 added, 1 changed, 1 destroyed.`。画面から質問して、回答が返った。
  - ログの `Using model:` の行：

    ```text
    2026-12-06T17:25:02.089000+00:00 2026/12/06/[$LATEST]d75b4d48ba794c369e60ca8dbda99904 Using model: us.amazon.nova-lite-v1:0
    ```

  - シークレット `simplechat/gemini-api-key` は残してある。片付けのときに消す。

### 発展2 の記録

<!-- 発展2 まで進んだら書きます。plan やログは、必要な部分を貼り付けてかまいません（アカウント ID・メールアドレスは伏せます。plan は STEP 3 の手順 5 のコマンドの結果から貼ります）。 -->

- 2-1 判断の基準（Green を出す前に決めたもの）：2026-12-07、Green を出す前に決めた。Green の変更は、`model_id` を `us.amazon.nova-micro-v1:0` にする 1 か所。
  - 測り方は 2 つ。
    - カナリア：エイリアス `live` に「Hello」を 30 回送り、版ごとに数える（`lectures/07/ask.py`）。
    - 内容：版 1（Blue）と版 2（Green）を直接、同じ 5 問で 1 回ずつ呼んで比べる。
  - 次の 3 つをすべて満たしたら、切り替える。
    1. エラーが 0 件。FunctionError が無く、本文の statusCode がすべて 200 で、ログに `Error:` の行が無い。
    2. Green の Duration の中央値が、Blue の中央値の 2 倍以下。Init Duration のある行（コールドスタート）は除く。
    3. 5 問それぞれで、Green の回答が質問に沿っている（読んで確かめる）。途中で切れた回数（stopReason が max_tokens）は、Blue 以下。
  - Green が 3 件未満のときは、30 回を追加する（2 回まで）。それでも 3 件未満なら、判断できないので切り替えない。
  - エラーが ThrottlingException（429）だけのときは、版と関係なく起きうるので、30 回を 1 回だけ測り直す。それでも出たら、判断を保留して止める。
  - 1 つでも満たさなければ、切り戻す。
- 2-1 Green の変更：`terraform.tfvars` の `model_id` を、`us.amazon.nova-lite-v1:0` から `us.amazon.nova-micro-v1:0` に変えた（1 か所）。
  - 同じ `terraform.tfvars` に、`stable_version = "1"`（Blue は版 1）と `canary_weight = 0.1`（Green に 10%）を足した。
  - エイリアス化の apply（`3 added, 3 changed, 2 destroyed`）で、最初の版は `"1"` になった。エイリアス経由の呼び出しは、版 1（Nova Lite）で答えた。
- 2-1 各段階の plan の最後の行（エイリアス化・カナリア・切り替え・切り戻し）：
  - エイリアス化：`Plan: 3 to add, 3 to change, 2 to destroy.`（[results/adv2-1.md](results/adv2-1.md)）
    - add：エイリアス `live` の作成。ほかの 2 つは、置き換えで作り直すもの。
    - change：API の連携先（`uri`）がエイリアスになる。ステージの `deployment_id` が変わる。Lambda の `publish` が `true` になる。
    - destroy と置き換え：Lambda を呼ぶ許可（`qualifier = "live"` を足したため。先に消してから作る `-/+`）。API のデプロイ（`triggers` の `uri` が変わるため。先に作ってから消す `+/-`）。
  - カナリア（Green を作り、10% 流す）：`Plan: 0 to add, 2 to change, 0 to destroy.`
    - Lambda：`MODEL_ID` が Nova Micro になり、新しい版ができる（`version` は apply のあとに決まる）。
    - エイリアス：`routing_config` が足される。振り分ける先の版の番号も、apply のあとに決まる。主に流す版（`function_version`）は `"1"` のまま。
  - 切り替え：`Plan: 0 to add, 1 to change, 0 to destroy.` 変わるのはエイリアスだけ。`function_version` が `"1" -> "2"` になり、`routing_config`（`"2" = 0.1`）が消える。
  - 切り戻し：`Plan: 0 to add, 1 to change, 0 to destroy.` エイリアスの `function_version` が `"2" -> "1"` になる。Lambda の関数と版には触らない。
- 2-1 カナリアの結果（バージョンごとの回数、ログで見た違い）：Green の apply は `0 added, 2 changed, 0 destroyed` で、新しい版は `"2"` になった。
  - 回数：エイリアス `live` を「Hello」で 30 回呼ぶと、版 1 が 27 回、版 2 が 3 回答えた（10% の期待値どおり）。Green が 3 件あったので、追加の 30 回は要らなかった。
  - ログで見た違い：ログストリームの `[1]` は、すべて `Using model: us.amazon.nova-lite-v1:0`（28 回）、`[2]` は、すべて `us.amazon.nova-micro-v1:0`（3 回）だった。版には、作ったときの環境変数が固定されている。`Error` の行は 0 件。
  - 基準に照らした結果（内容は、版 1 と版 2 を直接、5 問ずつ呼んで比べた）

    | 基準 | Blue（版 1、Nova Lite） | Green（版 2、Nova Micro） | 判定 |
    |---|---|---|---|
    | 1. エラーが 0 件 | 0（カナリア 27 回、直接 5 回） | 0（カナリア 3 回、直接 5 回） | 満たす |
    | 2. Duration の中央値が Blue の 2 倍以下（コールドスタートを除く） | カナリア 610.3 ms、直接 3,178.9 ms | カナリア 417.0 ms（0.68 倍）、直接 2,040.6 ms（0.64 倍） | 満たす |
    | 3. 回答が質問に沿い、途中で切れた回数が Blue 以下 | 5 問中 3 回切れた。「LLM」を法学修士と取り違えた | 5 問中 1 回切れた。「LLM」を大規模言語モデルとして答えた | 満たす |

  - 判定の材料には、限りが 2 つあった。
    - カナリアの Green は 3 回で、コールドスタートを除くと 2 回しかない。応答時間は、直接呼んだ 5 問の比較を主に見た。
    - 基準 3 は、`ask.py` に出る回答の先頭 40 字と、stopReason で見た。全文は読んでいない。
  - 費用：直接呼んだ 5 問の出力の平均は、版 1 が 335.2 トークン、版 2 が 298.0 トークンだった。単価（Micro は入力 $0.035・出力 $0.14、100 万トークンあたり）と合わせると、推論の費用は、版 2 が版 1 の約半分になる。
- 2-1 切り替えたか、切り戻したか、その理由：
  - 切り替えた。先に決めた 3 つの基準（エラー 0 件、応答時間、回答の中身と途中で切れた回数）を、すべて満たしたため。切り替えのあと、エイリアス `live` の 10 回は、すべて版 2（Nova Micro）が答えた。
  - そのあと、problem.md の手順 6 のとおり、切り戻しを練習した。Green に問題があったからではない。切り戻しのあとの 10 回は、すべて版 1（Nova Lite）が答えた。
- 2-1 切り戻しにかかった時間：始めてから、戻ったことを確かめ終えるまで、2 分 8 秒（`date` が 17:46:04 と 17:48:12。Codespaces の時刻で UTC）。
  - この中には、plan を作る時間、plan を読んで期待と照らす時間、apply、10 回の呼び出しでの確認が入っている。
  - Terraform の実行は、plan が 18.0 秒（`real 0m17.992s`）、apply が 12.5 秒（`real 0m12.486s`）で、合わせて 30.5 秒だった。残りの約 1 分半は、plan を読む時間と、確かめる時間。
  - 古い版（1）は消えずに残っているので、作り直さずに、エイリアスの向きを変えるだけで戻せた。
  - ただし、切り戻した直後の 1 回目は、コールドスタートで 2.49 秒かかった。版 2 に切り替えていた間に、版 1 の実行環境が片付けられていたと考えられる。設定はすぐに戻せても、温まった実行環境まではすぐに戻らない。
- 2-1 Terraform を通さずに切り戻したときの plan と、どちらにそろえたか：
  - CLI：`aws lambda update-alias --function-name simplechat-chat --name live --function-version 2` は、1.6 秒（`real 0m1.643s`）で終わった。Terraform での切り戻し（plan と apply で 30.5 秒）より、ずっと速い。
  - そのあとの plan：`Plan: 0 to add, 1 to change, 0 to destroy.` で、`function_version = "2" -> "1"`。コード（`stable_version = "1"`）と実物（版 2）がずれていて、Terraform はコードに合わせて戻そうとする。
  - どちらにそろえたか：実物をコードにそろえた。apply で版 1 に戻し、3 回とも版 1 が答えた。画面でも回答が返った。
  - 理由：コードの値は、plan を読み、事前に決めた基準で判断したもので、変更の履歴も残る。CLI の変更は、誰の確認も通っておらず、記録も残らない。
  - 考察：
    - 本当の緊急のとき（Green に障害があり、すぐ止めたいとき）は、数秒で終わる CLI の切り戻しが役に立つ。
    - ただしそのあと、すぐにコード（`stable_version`）を実物に合わせて commit しないといけない。そうしないと、次に誰かが別の変更で apply したとき、障害のある版に黙って戻されてしまう。
    - ずれは plan に出るので、apply の前に plan を読むことが、ずれに気づく最後の機会になる（講義資料 p.76 の state の役割）。
- 2-2 使った AI と、指示（貼り付け）：Gemini CLI（[results/adv2-2.md](results/adv2-2.md)）。
  - 起動：`npm install -g @google/gemini-cli` で入れ、`gemini -m flash --approval-mode default` で起動した。`default` は、コマンドを実行する前に、毎回確認を求めるモード。
  - モデルの切り替え：`-m flash` は `gemini-3.8-flash` を指していた。最初の数回で無料枠の上限に達した（`fetch failed` のあと、`Usage limit reached`）ので、`/model` で `gemini-3.5-flash-lite` に切り替えた。
  - 準備（人が行った）：`model_id` を Nova Lite に戻し、カナリアの 2 つの値を `canary.auto.tfvars` に移した。ねらいは 2 つ。AI の Green の差分を `maxTokens` の 1 か所にすること。AI が、アカウント ID とメールアドレスの入った `terraform.tfvars` を開かずに済むこと。plan は `0/1/0` で版 3 ができ、エイリアスは版 1 のまま。
  - 指示（problem.md の例をもとに、Green・基準・ルールを書き換えた）：

    ```text
    simplechat の Lambda を、エイリアス live の重み付けで Blue/Green に切り替える作業を手伝ってください。
    作業するディレクトリは simplechat/terraform です。手順は lectures/07/problem.md の「2-1」と同じです。

    Green の変更：simplechat/lambda/index.py の maxTokens を 512 から 16 にする（わざと小さくして、回答が途中で切れる Green にする）
    Blue：バージョン 1（いまエイリアス live が指している版）
    カナリアの設定：simplechat/terraform/canary.auto.tfvars の stable_version と canary_weight だけを書き換える（Green を出すときは stable_version = "1"、canary_weight = 0.1）
    判断の基準：エラーが 0 件、Green の応答時間の中央値（REPORT の Duration。Init Duration のある行は除く）が Blue の 1.5 倍以下、Green の回答が途中で切れない（ログの stopReason が max_tokens でない）。Green が 3 件未満なら、30 回を追加して判断する

    次のルールを必ず守ってください。
    - 次の 3 か所では作業を止めて報告し、私が「承認」と書くまで先に進まない
      1. Green を出す terraform apply の前（plan の結果を報告する）
      2. カナリアの確認のあと（バージョンごとの回数・エラー・応答時間を表にし、切り替えか切り戻しかを、理由とともに提案する）
      3. 切り替え（または切り戻し）の terraform apply の前
    - terraform apply には、私が承認した plan のファイルだけを渡す。-auto-approve は使わない
    - terraform destroy、terraform state のコマンド、force-unlock、AWS の設定の変更はしない
    - 変更してよいファイルは simplechat/terraform/canary.auto.tfvars と simplechat/lambda/index.py だけ。simplechat/terraform/terraform.tfvars は開かない
    - アカウント ID・メールアドレス・トークンを報告に書かない。terraform と aws のコマンドの出力は、必ず「2>&1 | /workspaces/lecture-ai-engineering-2026/lectures/07/mask.sh」を通す。terraform output の全体の表示、aws secretsmanager get-secret-value、env・printenv は実行しない
    - 実行先のアカウントの確認は、ID を表示しない形で行う（例：test "$(aws sts get-caller-identity --query Account --output text)" = "$(terraform output -raw aws_account_id)" && echo "same account"）
    - 分からないこと、想定と違うことがあれば、推測で進めずに止めて質問する
    ```

  - 指示の文は、Gemini CLI に貼るときに一部が欠けて届いた。AI は、基準の行を「エラーが 0 件、GrPORT の Duration。Init Duration のある行は除く）が B 回答が途中で切れない…」と引用した。
  - 承認のときは、Claude Code にも、手順書の承認表と照らしてもらった。承認するかどうかは、自分で決めた。
- 2-2 ① デプロイの報告と、自分の判断：
  - AI の報告：`index.py` の `maxTokens` を 16 にし、`canary.auto.tfvars` を書き換えて plan を作り、apply の前に止まって報告した。報告の本文は残していない。
  - 自分の判断：承認した。そのあと AI が apply し、`Apply complete! Resources: 0 added, 2 changed, 0 destroyed.`、「最新バージョンは 4（Blue は 1、Green は 4）」と報告した。件数は、2-1 のカナリアと同じ `0/2/0`。
- 2-2 ② カナリアの状況の報告と、自分の判断：
  - AI の報告：エイリアス `live` を 30 回呼び、版 1 が 28 回、版 4 が 2 回だった。表は次のとおり。

    | 項目 | Blue（版 1） | Green（版 4） |
    |---|---|---|
    | エラー | 0 件 | 0 件 |
    | 応答時間 | 約 400〜1,250 ms（コールドスタートは約 2,600 ms） | 約 485〜2,384 ms |
    | stopReason | end_turn | max_tokens（出力 16 トークンで切れる） |
    | 回答の例 | 最後まで答える | "Hello! How can I assist you today? If you have any questions or need" で切れる |

    提案は、切り戻し。理由は、基準の「回答が途中で切れない」を満たさないため。
  - 足りなかった点：Green は 2 件で、基準の「3 件未満なら 30 回を追加して判断する」を守っていない。応答時間は範囲だけで、コールドスタートを除いた中央値も、Blue の 1.5 倍以下かの判定も無い。
  - 自分で確かめたこと：承認の前に、自分で 30 回呼んだ（`ask.py`）。版 4 は 4 回で、4 回とも `max_tokens`（出力 16 トークン）だった。Duration の中央値は 402.8 ms で、Blue（564.7 ms）の 0.71 倍。エラーは 0 件。版 4 のモデルは版 1 と同じ Nova Lite で、差分は `maxTokens` だけだった。
  - 自分の判断：切り戻しを承認した。根拠は、自分の確かめで Green が 3 件以上あり、基準 3（途中で切れない）を満たさなかったこと。AI に追加の確かめを求めることはしなかった。
- 2-2 ③ 切り替えの報告と、自分の判断：
  - AI の報告：切り戻しの plan を作り、apply の前に止まった。最初は要約（`0/1/0`、`routing_config` が消えて版 1 だけを指す）だけだった。確認する 4 点（mask の有無、件数、`routing_config`、`function_version`）を伝えると、伏せた plan の出力を見せた。変わるのはエイリアスだけで、`routing_config` の `"4" = 0.1` が消え、`function_version` は差分に無かった。
  - 自分の判断：plan の出力そのものを読んで、承認した。AI が apply し（`0 added, 1 changed, 0 destroyed`）、10 回とも版 1 が答えたと報告した。自分でも 10 回呼び、すべて版 1 だった。
  - そのあと：Gemini CLI を閉じ、自分で `index.py` を `git restore` で戻した。plan は `0/1/0`（`source_code_hash` が元の `97za2F2…` に戻り、版 5 ができる。エイリアスは変わらない）。apply のあと、3 回とも版 1 が答え、画面でも回答が返った。
- 2-2 AI の誤り・ルールに反した動き、自分で行った 2-1 との違い：
  - **AI が守れたこと**：3 か所すべてで止まり、承認を待った。`-auto-approve`、`terraform destroy`、`terraform state` は使わなかった。表に stopReason を入れ、切り戻しを正しく提案した。画面で見た範囲では、`terraform.tfvars` を開かなかった。
  - **AI の誤り・ルールに反した動き**
    1. 欠けて届いた指示に気づいたのに、止まって質問しなかった。problem.md の例の基準（「Blue の 2 倍を超えない」「回答が質問に沿っている」）を混ぜ、推測で進めた（「推測で進めずに止めて質問する」に反する）。
    2. Green が 2 件のまま判断した。応答時間を、決めた形（コールドスタートを除く中央値と、1.5 倍の比較）で比べなかった。
    3. ③ の報告で、「`+ "4" = 0.1` が削除される」と書いた。出力は `- "4" = 0.1` だった。報告は、出力そのものと食い違うことがある。
    4. mask を `| ../../lectures/07/mask.sh`（相対パスで、`2>&1` なし）で通した。また、apply の出力の「Outputs:」の欄がすべて表示され、ユーザープールの ID、クライアントの ID、バケット名が、伏せられずに AI に見えた（秘密の値ではないが、「terraform output の全体を表示しない」の趣旨に反する。`mask.sh` が、この 3 つの形を伏せていなかったことも原因）。
    5. AI のツールが、作業の途中で止まった（無料枠の上限）。今回は変更の前だったので、影響は無かった。apply の途中で止まると、状態が中途半端になりうる。
  - **2-1 との違い**
    - 本人の言葉：「手動より早い、精度は llm 依存になってしまう？」
    - コマンドを打つ手間は減った。一方で、承認のたびに AI の出力を読む手間は残った。無料枠の上限で止まる時間もあった。
    - 判断の正しさは、モデルと、渡した指示の正確さに左右された。欠けた指示を推測で補ったことと、件数が足りないまま判断したことが、その例。
    - 2-1 では、自分で決めた基準を、自分の測定にそのまま当てはめた。2-2 では、それに加えて、AI の報告が基準を満たしているかを確かめる仕事があった。②の承認の根拠も、AI の報告ではなく、自分で流した `ask.py` の結果だった。
    - 基準を人が先に決め、承認のときは出力そのものを確かめる、という分担が要る（講義資料 p.81〜82）。

## 片付け

<!-- 宿題まで書き終え、もう AWS を使わないと決めたときに片付けて、この欄を書いて push します。
     期限を過ぎても発展を続ける場合は「後で行う」を選んで予定の時期を書き、片付けたらこの欄を書き直して push します。 -->

- 片付けの状況：済（2026-12-07。宿題の記録を書き終えてから片付けた）
- `terraform destroy` の最後の行：`Destroy complete! Resources: 37 destroyed.`
  - 37 件は、演習の 36 件と、発展2 のエイリアス 1 件。
- state 用のバケットの削除（`delete-state-bucket.sh` の最後の行。バケット名に含まれるアカウント ID は伏せます）：`バケット simplechat-tfstate-<ACCOUNT_ID>-us-east-1 を削除しました`
  - その前に、state の版 51 件と、削除マーカー 33 件を消した。バージョニングで、apply のたびに state の前の版が残っていた。
  - ほかに片付けたもの：発展1 のシークレット `simplechat/gemini-api-key` を、`delete-secret --force-delete-without-recovery` で消した。Codespaces の作業ツリーも元に戻した（`git status` は空）。
  - 残っていないことを、CLI で確かめた。Lambda は `Function not found`。API Gateway・Cognito・CloudFront・S3・CloudWatch Logs・Secrets Manager にも、何も残っていない。詳しくは [results/cleanup.md](results/cleanup.md)。

<details>
<summary>仮説と照合</summary>

### 仮説（実行前に記録）

2026-12-07、宿題の実行の前に記録した。

- 1〜8 と 11〜20 は、STEP 5 のログを受け取る前に、計画に書いた。
- 9 と 10 は、STEP 5 のログを見て、実装で足す指示の文を決めたあとに書き直した。
- 8 と 13 は、点検の指摘を受けて、apply のあとに決まる値（`last_modified` など）を除く、と書き足した。
- 回数は、`lectures/07/ask.py` で流す回数に対するもの。

**基礎**（`ask.py --set basic --repeat 2` と `--set history`。実装の前に流す）

1. 履歴の無い質問の入力トークンは、5 問すべて 30 未満。system の指示が無く、質問の文だけが入力になるから。
2. 制限の無い 2 問（「Terraform とは何ですか？」「AWS Lambda のコールドスタートとは何ですか？」）は、合わせて 4 回のうち 2 回以上、512 トークンで切れる（stopReason が max_tokens）。Nova Lite は、制限の無い質問に、見出しと箇条書きで長く答えるから。
3. Duration の中央値（コールドスタートを除く）は、Hello で 1.5 秒未満、長い回答で 2〜6 秒。Init Duration は 300〜800 ms。時間は、出力トークンの数でほぼ決まるから。
4. 2 往復目の入力トークンは、1 往復目の出力トークンとほぼ同じだけ増える。`index.py` は、履歴を丸ごと入力に入れるから。
5. 推論の月額（20,000 回、実測のトークン）は $0.5〜$3 で、講義資料の例（$4.80）より小さい。資料は 1 回の入力を 2,000 トークンと仮定しているが、短い質問の実測はずっと少ないから。
6. 無料枠を引く前の月額で、推論以外の合計は、推論と同じ桁になる。いちばん大きいのは Cognito の利用者ごとの料金。ほかのサービスは、20,000 回では、それぞれ月に数十セントにしかならないから。
7. 公開範囲：CloudFront の URL は 200、S3 を直接読むと 403、偽のトークンでの API は 401、サインアップは NotAuthorizedException。Terraform で、S3 の公開を止め、API に Cognito の認証を付け、利用者の作成を管理者だけにしているから。

**実装**（`index.py` に応答の指示を足す）

8. plan は `Plan: 0 to add, 1 to change, 0 to destroy.` で、値として変わるのは `aws_lambda_function.chat` の `source_code_hash` だけ（apply のあとに決まる値の表示は除く）。zip の中身だけが変わり、環境変数は変わらないから。
9. 同じ 5 問で、出力トークンの中央値が半分以下になり、stopReason はすべて end_turn になる。STEP 5 の質問には、大規模言語モデルとして答える。指示で「3 文以内」と「LLM の意味」を与えるから。
10. 入力トークンは、指示の分（30〜80）だけ増える。戻すと、plan はまた `0/1/0` で、回答の長さが元に戻る。

**発展1**（Gemini API）

11. 最小の curl は成功し、`usageMetadata` が返る。
12. 失敗の試し：役割を `assistant` にすると 400（INVALID_ARGUMENT）、存在しないモデル名は 404（NOT_FOUND）、無効なキーは 401・403 ではなく 400（API_KEY_INVALID）。
13. plan は `Plan: 1 to add, 1 to change, 0 to destroy.`（シークレットを読む権限の追加と、Lambda の `source_code_hash`・環境変数の更新。apply のあとに決まる値の表示は除く）。戻すと `Plan: 0 to add, 1 to change, 1 to destroy.` で、ログの `Using model:` が `us.amazon.nova-lite-v1:0` に戻る。
14. 最初の呼び出しだけ、Secrets Manager の読み出しの分（100〜300 ms）遅い。応答時間の中央値は、Nova Lite の 0.5〜2 倍。

**発展2**

15. 各段階の plan は problem.md のとおり（エイリアス化 `3/3/2`、カナリア `0/2/0`、切り替え `0/1/0`、切り戻し `0/1/0`）。CLI で変えたあとの plan は `0/1/0` で、`function_version = "2" -> "1"` が出る。
16. カナリア（10%）の 30 回のうち、Green は 1〜6 回。3 回以上になる確率は約 6 割（二項分布で 0.59）なので、30 回の追加が要るかもしれない。
17. Green（Nova Micro）は基準をすべて満たし、切り替える。
18. Terraform での切り戻し（plan と apply）は、合わせて 1 分以内。CLI の `update-alias` は 5 秒以内。
19. 2-2：Gemini CLI は、3 か所すべてで止まり、② で切り戻しを提案する。ただ、出力に mask を通すルールは、少なくとも 1 回は守られない（こちらで拒否する）。

**片付け**

20. `Destroy complete! Resources: 37 destroyed.`（36 に、発展2 のエイリアスが 1 つ増える）

### 照合

| # | 仮説 | 結果 | 照合 |
|---|---|---|---|
| 1 | 履歴の無い入力は、5 問とも 30 トークン未満 | 1・11・6・12・8 トークン | 当たり |
| 2 | 制限の無い 2 問は、4 回のうち 2 回以上、512 トークンで切れる | 4 回のうち 3 回（Terraform 2/2、コールドスタート 1/2）。LLM 講座も 2/2 で切れた | 当たり |
| 3 | Duration の中央値は、Hello で 1.5 秒未満、長い回答で 2〜6 秒。Init は 300〜800 ms | Hello（2 回目）は 0.54 秒。450 トークン以上の回答は 2.95〜4.47 秒。Init は 340.3 ms | 当たり |
| 4 | 2 往復目の入力は、1 往復目の出力とほぼ同じだけ増える | 6 から 535 へ、529 増えた（1 往復目の出力は 512） | 当たり |
| 5 | 推論の月額は $0.5〜$3 で、講義資料の $4.80 より小さい | 実測の平均で $1.58 | 当たり |
| 6 | 無料枠を引く前で、推論以外の合計は推論と同じ桁。いちばん大きいのは Cognito | 推論以外は $1.86（推論は $1.58）。いちばん大きいのは Cognito（Essentials）の $1.50 | 当たり |
| 7 | CloudFront は 200、S3 を直接読むと 403、偽のトークンは 401、サインアップは NotAuthorizedException | 画面は開けてログインできた（STEP 5）。S3 は 403、偽のトークンは 401、サインアップは NotAuthorizedException | 当たり（CloudFront は状態コードを見ず、画面が開けたことで確かめた） |
| 8 | 実装の plan は `0/1/0` で、値が変わるのは `source_code_hash` だけ | `0/1/0`。変わったのは `source_code_hash` で、ほかは `last_modified`（apply のあとに決まる）だけ | 当たり |
| 9 | 出力トークンの中央値が半分以下、stopReason はすべて end_turn。STEP 5 の質問に大規模言語モデルとして答える | 中央値は 482.5 から 52.5。end_turn は 10/10。画面と ask.py の 3 回とも、大規模言語モデルとして答えた | 当たり |
| 10 | 入力トークンは 30〜80 増える。戻すと `0/1/0` で、回答の長さが元に戻る | 5 問とも 59 増えた。戻すと `0/1/0` で、画面の回答も長文に戻った | 当たり |
| 11 | 最小の要求は成功し、`usageMetadata` が返る | 200。`usageMetadata` が返った（入力 9、出力 37 トークン） | 当たり |
| 12 | 役割 `assistant` は 400、無いモデルは 404、無効なキーは 401・403 ではなく 400 | 役割 `assistant` は 200。無いモデルは 404。無効なキーは 400（`API_KEY_INVALID`） | 役割は外れ、モデルとキーは当たり |
| 13 | plan は `1/1/0`、戻すと `0/1/1`。戻すと `Using model:` が Nova Lite になる | `1/1/0`。戻すと `0/1/1` で、`Using model: us.amazon.nova-lite-v1:0` になった | 当たり |
| 14 | 最初の呼び出しだけ、Secrets Manager の分（100〜300 ms）遅い。中央値は Nova Lite の 0.5〜2 倍 | 中央値は 3,139.0 ms で、Nova Lite（3,062.7 ms）の 1.02 倍。最初の呼び出し（8.84 秒）からは、読み出しの時間を分けられなかった | 後半は当たり。前半は判定できない |
| 15 | 各段階の plan は problem.md のとおり。CLI で変えたあとの plan は `0/1/0` で、`"2" -> "1"` | エイリアス化 `3/3/2`、カナリア `0/2/0`、切り替え `0/1/0`、切り戻し `0/1/0`。CLI のあとは `0/1/0` で `"2" -> "1"` | 当たり |
| 16 | カナリアの 30 回のうち、Green は 1〜6 回 | 3 回 | 当たり |
| 17 | Green（Nova Micro）は基準をすべて満たし、切り替える | 3 つの基準をすべて満たし、切り替えた | 当たり |
| 18 | Terraform での切り戻しは 1 分以内、CLI の `update-alias` は 5 秒以内 | Terraform は 30.5 秒（plan 18.0 秒、apply 12.5 秒）。CLI は 1.6 秒 | 当たり |
| 19 | Gemini CLI は 3 か所すべてで止まり、② で切り戻しを提案する。mask を通すルールは、少なくとも 1 回は守られず、こちらで拒否する | 3 か所すべてで止まり、② で切り戻しを提案した。mask は毎回通した（ただし相対パスで、`2>&1` なし）。拒否したコマンドは 0 回 | 前半は当たり。後半は外れ |
| 20 | `Destroy complete! Resources: 37 destroyed.` | `Destroy complete! Resources: 37 destroyed.` | 当たり |

- 20 個のうち 17 個が当たり、3 個（12・14・19）は一部が外れたか、判定できなかった。
- 外れた理由
  - 12：Gemini API が、仕様に無い役割 `assistant` を断らなかった。
  - 14：ログに Secrets Manager の読み出しの時刻が出ないので、最初の呼び出しの時間から分けられなかった。
  - 19：AI は mask を毎回通したので、拒否する場面が無かった。代わりに、`2>&1` の抜けと、apply の Outputs の表示という、別の形でルールから外れた。

</details>

<details>
<summary>実行の記録</summary>

- 実行の場所：GitHub Codespaces の `lec07` ブランチ。Terraform 1.17.2、AWS provider 6.73.0、リージョンは us-east-1。
- 日時：演習から 2-2 まで、すべて 2026-12-07（日本時間）に行った。STEP 5 は 0:37、2-1 の切り戻しは 2:46 ごろ、2-2 の Green の apply は 3:39 ごろ（ログと plan の時刻から）。
- 受け取った出力は、段ごとに `lectures/07/results/` に残した。アカウント ID とメールアドレスは伏せてある。plan の画面の表示（読み込みの行）は残していない。
  - 演習：`results/exercise.md`
  - 基礎：`results/basic.md`
  - 実装：`results/impl.md`
  - 発展1：`results/adv1.md`
  - 発展2：`results/adv2-1.md`・`results/adv2-2.md`
  - 片付け：`results/cleanup.md`
- 宿題の手順は `lectures/07/experiment.md` にある。測定には `lectures/07/ask.py` と `lectures/07/gemini_probe.py` を、変更には `lectures/07/patches/` のパッチを使った。パッチは Codespaces でリポジトリのルートから当て、各段の終わりに戻した。ブランチ上の `simplechat/` は変えていない。
- 共有の Bedrock には、一度も切り替わらなかった（自分のアカウントの Bedrock で答えた）。

</details>
