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

## I-3：apply

```text
$ terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log | grep -E '^(Apply complete|Error)'
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.
```

## I-3：画面で「LLM講座について」を送った回答（変更の後）

```text
LLM講座は、大規模言語モデルの仕組みや応用技術を学ぶものです。自然言語処理や機械学習の基礎が中心です。実践的なプログラミングも含まれています。
```

## I-3：後の測定 `python3 ../../lectures/07/ask.py --set basic --repeat 2 2>&1 | mask`

```text
開始: 2026-12-07 01:59:47 JST
関数: simplechat-chat
セット: basic（質問 5 件）× 2 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=60 out=13 | stop=end_turn | dur=445.5ms | init=- | mem=90MB | 共有=なし | 2.47s | こんにちは！何かお手伝いできますか？
#02 | 桃太郎の話を3行で教えて | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=70 out=36 | stop=end_turn | dur=542.5ms | init=- | mem=90MB | 共有=なし | 2.03s | 桃太郎は鬼退治に出発する。⏎犬・猿・雉が仲間になる。⏎鬼を倒し、宝を取り戻した。
#03 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=65 out=51 | stop=end_turn | dur=805.2ms | init=- | mem=90MB | 共有=なし | 2.29s | Terraform はインフラストラクチャをコードとして記述し、クラウドやネット…
#04 | AWS Lambda の… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=71 out=65 | stop=end_turn | dur=596.3ms | init=- | mem=90MB | 共有=なし | 2.15s | AWS Lambda のコールドスタートは、初めて関数が実行される際の遅延のこと…
#05 | LLM 講座について教え… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=67 out=78 | stop=end_turn | dur=733.0ms | init=- | mem=90MB | 共有=なし | 2.28s | LLM 講座は、大規模言語モデルの理論、構築、応用を学ぶものです。言語処理、自然…
#06 | Hello | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=60 out=13 | stop=end_turn | dur=436.1ms | init=- | mem=90MB | 共有=なし | 1.92s | こんにちは！何かお手伝いが必要ですか？
#07 | 桃太郎の話を3行で教えて | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=70 out=50 | stop=end_turn | dur=772.4ms | init=- | mem=90MB | 共有=なし | 2.29s | 桃太郎は、お化け退治のために鬼ヶ島へ向かった。  ⏎仲間を集め、鬼退治に成功し、…
#08 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=65 out=54 | stop=end_turn | dur=650.1ms | init=- | mem=90MB | 共有=なし | 2.15s | Terraform はインフラストラクチャをコードで管理するツールです。  ⏎ク…
#09 | AWS Lambda の… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=71 out=64 | stop=end_turn | dur=673.9ms | init=- | mem=90MB | 共有=なし | 2.16s | AWS Lambda のコールドスタートとは、初めて関数が実行される際の遅延のこ…
#10 | LLM 講座について教え… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=67 out=60 | stop=end_turn | dur=770.2ms | init=- | mem=90MB | 共有=なし | 2.32s | LLM 講座では、大規模言語モデルの基礎から応用まで学べます。学習内容には、モデ…

== まとめ（ExecutedVersion ごと） ==
v=$LATEST
  件数 10 / エラー 0 / コールドスタート 0
  Duration 中央値 662.0ms（コールドスタートを除く） / 最大 805.2ms
  トークン 中央値 入力 67 / 出力 52.5
  stop: end_turn=10
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Hello | 件数 2 | 出力トークン 中央値 13 | stop: end_turn=2 | 回答の文字数 中央値 18.5
桃太郎の話を3行で教えて | 件数 2 | 出力トークン 中央値 43 | stop: end_turn=2 | 回答の文字数 中央値 54
Terraform とは何ですか？ | 件数 2 | 出力トークン 中央値 52.5 | stop: end_turn=2 | 回答の文字数 中央値 99
AWS Lambda のコールドスタートとは何ですか？ | 件数 2 | 出力トークン 中央値 64.5 | stop: end_turn=2 | 回答の文字数 中央値 106
LLM 講座について教えて | 件数 2 | 出力トークン 中央値 69 | stop: end_turn=2 | 回答の文字数 中央値 102
```

## I-3：後の測定 `python3 ../../lectures/07/ask.py --set history 2>&1 | mask`

```text
開始: 2026-12-07 02:00:12 JST
関数: simplechat-chat
セット: history（質問 2 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=65 out=48 | stop=end_turn | dur=623.5ms | init=- | mem=90MB | 共有=なし | 2.30s | Terraform はインフラストラクチャをコードで管理するツールです。クラウド…
#02 | いまの説明を、もっと短く… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=130 out=18 | stop=end_turn | dur=508.2ms | init=- | mem=90MB | 共有=なし | 2.03s | Terraform はインフラの自動化とコード管理を可能にするツールです。

== まとめ（ExecutedVersion ごと） ==
v=$LATEST
  件数 2 / エラー 0 / コールドスタート 0
  Duration 中央値 565.9ms（コールドスタートを除く） / 最大 623.5ms
  トークン 中央値 入力 97.5 / 出力 33
  stop: end_turn=2
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Terraform とは何ですか？ | 件数 1 | 出力トークン 中央値 48 | stop: end_turn=1 | 回答の文字数 中央値 95
いまの説明を、もっと短くまとめてください。 | 件数 1 | 出力トークン 中央値 18 | stop: end_turn=1 | 回答の文字数 中央値 37
```

## 集計（Claude が、results/basic.md の前の測定と比べて計算）

| | 変更の前 | 変更の後 |
|---|---:|---:|
| 入力トークン（平均） | 7.6 | 66.6 |
| 出力トークン（平均） | 326.9 | 48.4 |
| 出力トークン（中央値） | 482.5 | 52.5 |
| 512 トークンで切れた回数 | 5/10 | 0/10 |
| Duration の平均（ms、コールドスタートを除く） | 2,597.8 | 642.5 |
| Duration の中央値（ms、コールドスタートを除く） | 3,062.7 | 662.0 |
| 「LLM 講座」を大規模言語モデルとして答えた回数 | 0/2 | 2/2 |
| 推論の月額（20,000 回、USD） | 1.58 | 0.31 |

- 入力トークンは、5 問とも 59 ずつ増えた（Hello は 1 から 60、桃太郎は 11 から 70 など）。足した指示の長さが 59 トークン。
- 変更の後の推論の月額：20,000 ×（66.6 × $0.06 ＋ 48.4 × $0.24）÷ 1,000,000 ＝ $0.31。入力の分が 26% になった。
- 2 往復目の入力は、535 トークンから 130 トークンに減った。1 往復目の回答が短くなったため。

## I-4：戻したときの plan（`git restore simplechat/lambda/index.py` のあと）

`git status` は空（`nothing to commit, working tree clean`）。

```text
Terraform used the selected providers to generate the following execution
plan. Resource actions are indicated with the following symbols:
  ~ update in-place

Terraform will perform the following actions:

  # aws_lambda_function.chat will be updated in-place
  ~ resource "aws_lambda_function" "chat" {
        id                             = "simplechat-chat"
      ~ last_modified                  = "2026-12-06T16:58:01.000+0000" -> (known after apply)
      ~ source_code_hash               = "IYeNkx43HYdBCTQ5MHiT24zbDkIpABBJDRHb4/boajY=" -> "97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM="
        tags                           = {}
        # (30 unchanged attributes hidden)

        # (4 unchanged blocks hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.
```

- `source_code_hash` は、STEP 3 の plan の値（`97za2F2JQ5p2DkQFhVZZKgsRebHPG5rElraaqnXIPoM=`）に、そのまま戻った。

## I-4：戻したあとの画面

apply のあと、画面で「LLM講座について」を送ると、長い回答が返った（ユーザーの報告。指示を足す前と同じ）。

回答の冒頭（ユーザーが貼ったもの）：

```text
LLM（Large Language Model）講座は、大規模言語モデルの仕組み、応用技術、および実践的なプログラミングスキルを学ぶための教育プログラムです。以下は、一般的なLLM講座でカバーされる主要なトピックです：
```

- 指示が無いのに、「LLM」を大規模言語モデルとして答えた。画面は、それまでの会話を毎回送るので、直前の指示ありの回答が履歴に入っていた可能性が高い。

## I-4：戻したあとの測定（履歴なし）`python3 ../../lectures/07/ask.py --set basic 2>&1 | mask`

```text
開始: 2026-12-07 02:07:52 JST
関数: simplechat-chat
セット: basic（質問 5 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=1 out=78 | stop=end_turn | dur=951.7ms | init=- | mem=90MB | 共有=なし | 2.82s | Hello! How can I assist you today? If yo…
#02 | 桃太郎の話を3行で教えて | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=11 out=91 | stop=end_turn | dur=1185.1ms | init=- | mem=90MB | 共有=なし | 2.68s | 昔、ある村に年頃の息子がいない老夫婦がいました。突然、村に桃が流れ着き、中から赤…
#03 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=6 out=512 | stop=max_tokens | dur=4280.2ms | init=- | mem=90MB | 共有=なし | 6.03s | Terraform は、インフラストラクチャをコードとして記述し、プロビジョニン…
#04 | AWS Lambda の… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=12 out=512 | stop=max_tokens | dur=3071.9ms | init=- | mem=90MB | 共有=なし | 4.81s | AWS Lambda におけるコールドスタート（Cold Start）とは、La…
#05 | LLM 講座について教え… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=8 out=512 | stop=max_tokens | dur=3606.6ms | init=- | mem=90MB | 共有=なし | 5.12s | LLM（Master of Laws、法学修士）講座は、法学の専門知識を深めたい…

== まとめ（ExecutedVersion ごと） ==
v=$LATEST
  件数 5 / エラー 0 / コールドスタート 0
  Duration 中央値 3071.9ms（コールドスタートを除く） / 最大 4280.2ms
  トークン 中央値 入力 8 / 出力 512
  stop: max_tokens=3 end_turn=2
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Hello | 件数 1 | 出力トークン 中央値 78 | stop: end_turn=1 | 回答の文字数 中央値 314
桃太郎の話を3行で教えて | 件数 1 | 出力トークン 中央値 91 | stop: end_turn=1 | 回答の文字数 中央値 116
Terraform とは何ですか？ | 件数 1 | 出力トークン 中央値 512 | stop: max_tokens=1 | 回答の文字数 中央値 1118
AWS Lambda のコールドスタートとは何ですか？ | 件数 1 | 出力トークン 中央値 512 | stop: max_tokens=1 | 回答の文字数 中央値 958
LLM 講座について教えて | 件数 1 | 出力トークン 中央値 512 | stop: max_tokens=1 | 回答の文字数 中央値 872
```

- 履歴が無いと、また法学修士と取り違えた。入力トークンも、変更の前と同じ値（1・11・6・12・8）に戻った。
