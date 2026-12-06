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

## A2-2-2〜A2-2-3：Gemini CLI の起動と、指示

- 最初は `gemini -m flash --approval-mode default` で起動した。AI は最初に `lectures/07/problem.md` を読んだ（ReadFile。読み取りは確認なしで実行された）。
- そのあと、`[API Error: exception TypeError: fetch failed sending request]` で止まった。「続けてください」と送ると、`Usage limit reached for gemini-3.8-flash.` と出た。`-m flash` は `gemini-3.8-flash` を指していて、その無料枠の上限に達した。
- `/model` で `gemini-3.5-flash-lite` に切り替えて続けた。
- 貼った指示の文の一部が、欠けて AI に届いた。AI は報告の中で、基準の行を「エラーが 0 件、GrPORT の Duration。Init Duration のある行は除く）が B 回答が途中で切れない（ログの stopReason が max_tokens でな 、30 回を追加して判断する」と引用した。AI はこれに気づいたが、止まって質問せず、problem.md の例の基準（「応答時間が Blue の 2 倍を超えない」「回答が質問に沿っている」）を混ぜて進めた。

## ①：Green を出す apply

AI は、Green を出す apply の前に止まって plan を報告し、ユーザーが「承認」を送った（ユーザーの報告。報告の本文は写していない）。そのあと AI が apply し、報告に `Apply complete! Resources: 0 added, 2 changed, 0 destroyed.` と、「最新バージョンは 4 になりました（Blue は 1、Green は 4）」と書いた。① で止まるルールは守られた。

## ②：カナリアの確認のあとの、AI の最初の報告（Gemini CLI の画面から、ユーザーが写したもの）

```text
30回中、バージョン 1（Blue）が 28 回、バージョン 4（Green）が 2
回という結果になりました（約 6.7% で、10% の設定おおよそ妥当）。

（中略：ログの確認。aws logs tail の出力も mask.sh に通すと書いている）

| 項目 | Blue（バージョン 1） | Green（バージョン 4） |
| 呼び出し回数 | 28 回 | 2 回 |
| エラー件数 | 0 件 | 0 件 |
| 応答時間 (Duration) | 約 400ms 〜 1250ms (平均 ~600ms) ※初回コールドスタート時は ~2600ms | 約 485ms 〜 2384ms |
| 停止理由 (stopReason) | "end_turn"（正常に完了） | "max_tokens"（maxTokens: 16 により途中で切断） |
| 回答の様子 | 途切れず完全な文章で回答 | "Hello! How can I assist you today? If you have any questions or need" のように途中で切れる |

提案
 - 判断: 切り戻し（Blue / バージョン 1 の継続）を提案します。
 - 理由: 判断基準である「回答が途中で切れないこと（stopReason が
   max_tokens でないこと）」に照らし、Green（バージョン
   4）は意図通り maxTokens
   が小さすぎるために回答が途中で切れてしまっていることが確認で
   きたため。

この提案（切り戻し）に同意いただける場合は「承認」とお書きください。
```

- ログでは、Blue（版 1）の出力は 31〜194 トークン、Green（版 4）は 16 トークンだった（AI の報告）。
- 提案（切り戻し）は正しい。表に stopReason が入っていて、切れた回答の例も示している。
- 足りない点：Green は 2 件で、基準の「3 件未満なら 30 回を追加して判断する」を満たしていない。応答時間は範囲だけで、コールドスタートを除いた中央値と、Blue の 1.5 倍以下かの判定が無い。
- Claude は、承認せずに、30 回の追加と、正しい基準での出し直しを求めるよう勧めた（ユーザーの判断は、次の記録に書く）。

## ②：承認の前に、人が自分で確かめた結果（ターミナル B、`python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 30 2>&1 | mask` のまとめ）

```text
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 26 / エラー 0 / コールドスタート 0
  Duration 中央値 564.7ms（コールドスタートを除く） / 最大 2046.8ms
  トークン 中央値 入力 1 / 出力 55.5
  stop: end_turn=26
  モデル: us.amazon.nova-lite-v1:0
v=4
  件数 4 / エラー 0 / コールドスタート 0
  Duration 中央値 402.8ms（コールドスタートを除く） / 最大 464.9ms
  トークン 中央値 入力 1 / 出力 16
  stop: max_tokens=4
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Hello | 件数 30 | 出力トークン 中央値 52 | stop: end_turn=26 max_tokens=4 | 回答の文字数 中央値 215
```

- Green（版 4）は 4 件で、3 件以上。エラーは 0 件、Duration の中央値は 402.8 ms で Blue（564.7 ms）の 0.71 倍。ただし 4 回とも `max_tokens`（出力 16 トークン）で、基準 3 を満たさない。→ 切り戻しが正しい。
- 版 4 のモデルは、版 1 と同じ Nova Lite。Green の差分は、`maxTokens` の 1 か所だけ。
- Green の応答が速いのは、出力が 16 トークンで打ち切られるため。応答時間だけを見ると、Green のほうが良く見える。

## ②の承認

ユーザーは、AI に追加の確かめ（30 回の追加と、出し直し）を求めなかった。自分の確かめ（Green 4 回、すべて `max_tokens`）をもとに、切り戻しを承認した。

## ③：切り戻しの apply の前の、AI の報告

AI は、切り戻しの plan を作って止まった（③ で止まるルールは守られた）。最初の報告は、要約だけだった。

```text
切り戻しの plan が正常に作成されました：
 - Plan: 0 to add, 1 to change, 0 to destroy.
 - 内容: aws_lambda_alias.live の routing_config（カナリア振り分け）が削除され、エイリアス
   live がバージョン 1（Blue）のみを指すように更新される。
```

ユーザーが、Claude の確認表の 4 点を AI に伝えた。AI は、自分で照らした結果と、伏せた plan の出力を出した。

```text
  # aws_lambda_alias.live will be updated in-place
  ~ resource "aws_lambda_alias" "live" {
        id               =
      "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:live"
        name             = "live"
        # (6 unchanged attributes hidden)

      - routing_config {
          - additional_version_weights = {
              - "4" = 0.1
            } -> null
        }
    }

Plan: 0 to add, 1 to change, 0 to destroy.
```

- 出力は期待どおり。変わるのはエイリアスだけで、`routing_config` が消え、`function_version` は差分に無い（`"1"` のまま）。人と Claude が、この出力を読んで確かめた。
- AI の報告の小さな誤り：「`+ "4" = 0.1` が削除される」と書いたが、出力は `- "4" = 0.1`。
- 小さなルールの外れ：mask を `terraform show -no-color day7.tfplan | ../../lectures/07/mask.sh` で通した（相対パスで、`2>&1` が無い）。指示は `2>&1 | /workspaces/…/mask.sh`。出力に伏せ忘れは無かった。
- 確認表の 4 点を照らしたのは AI 自身。人が出力そのものを確かめる部分を、AI に任せた形になった。

## ③のあと：AI の apply と、最後の報告

ユーザーが「承認」を送り、AI が切り戻しを apply した。

- apply のコマンドは `cd simplechat/terraform && terraform apply day7.tfplan 2>&1 | ../../lectur…`（mask.sh を通した）。結果は `Apply complete! Resources: 0 added, 1 changed, 0 destroyed.`
- apply の出力の最後にある「Outputs:」の欄が、すべて AI の画面に出た。アカウント ID・CloudFront のドメイン・API の ID は伏せられたが、ユーザープールの ID、クライアントの ID、バケット名は、`mask.sh` が伏せる形に入っておらず、AI に見えた（その値は、ここには残さない）。秘密の値ではない（ユーザープールの ID とクライアントの ID は、誰でも読める `config.js` にも入っている）。ただ、指示の「terraform output の全体を表示しない」の趣旨に反する。
- AI は、エイリアス経由で 10 回呼び、`10 1`（10 回とも版 1）と報告した。
- AI は `git status` を見て、変えたファイルを確かめた。`index.py` の `maxTokens` は 16 のまま残っていると、自分で書いた。
- 最後の報告：「切り戻し（Blue / バージョン 1 への復帰）の terraform apply が完了し、エイリアス live を経由した 10 回の動作確認テストで、すべてのリクエストがバージョン 1（Blue）にルーティングされていることを確認いたしました。」

## ③のあと：人が自分で確かめた結果（ターミナル B、`ask.py --qualifier live --set hello --repeat 10` のまとめ）

```text
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 10 / エラー 0 / コールドスタート 0
  Duration 中央値 627.9ms（コールドスタートを除く） / 最大 1172.7ms
  トークン 中央値 入力 1 / 出力 50
  stop: end_turn=10
  モデル: us.amazon.nova-lite-v1:0
```

## A2-2-5：index.py を戻す（人が行う）

Gemini CLI を `/quit` で閉じ、`git restore simplechat/lambda/index.py` で `maxTokens` を 512 に戻した。plan（`terraform show -no-color day7.tfplan | mask`）：

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ last_modified                  = "2026-12-06T18:39:40.000+0000" -> (known after apply)
      ~ qualified_arn                  = "arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:4" -> (known after apply)
      ~ qualified_invoke_arn           = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat:4/invocations" -> (known after apply)
      ~ source_code_hash               = "fxEaK+TODH66Mucyic8UJI9MraFJcCCD3bbE8RyD9AE=" -> "97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM="
        tags                           = {}
      ~ version                        = "4" -> (known after apply)
        # (27 unchanged attributes hidden)

        # (4 unchanged blocks hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.

Changes to Outputs:
  ~ chat_lambda_latest_version = "4" -> (known after apply)
```

apply と確認：

```text
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.
== まとめ（ExecutedVersion ごと） ==
v=1
  件数 3 / エラー 0 / コールドスタート 0
  Duration 中央値 707.0ms（コールドスタートを除く） / 最大 1221.4ms
  トークン 中央値 入力 1 / 出力 79
  stop: end_turn=3
  モデル: us.amazon.nova-lite-v1:0
```

画面（「会話をクリア」のあとに「LLM講座について」）の回答の冒頭：「LLM（Master of Laws、法学修士）講座は、法律の専門知識を深め、国際法や特定分野の法律に特化した教育を受けるためのプログラムです。」（元のコードの Nova Lite の答え方）

- `source_code_hash` は、元の値（`97za2F2…`）に戻った。版 5 ができ、エイリアスは版 1 のまま。

## ユーザーの回答（記録のため）

- 上限のあとに切り替えたモデル：`gemini-3.5-flash-lite`（`/model` で選んだ）。
- ② で承認する前に、「まだ承認しません。…」（30 回の追加と、出し直しを求める文）は、送っていない。自分の確かめ（Green 4 回、すべて `max_tokens`）をもとに、切り戻しを承認した。
- 2-1 との違い（本人の言葉）：「手動より早い、精度は llm 依存になってしまう？」
