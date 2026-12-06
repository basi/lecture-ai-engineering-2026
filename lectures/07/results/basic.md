# 第7回 基礎（実装の前の測定）の記録

Codespaces で流した `ask.py` の出力を、ユーザーから受け取ったまま残す（出力は `mask` を通してある）。応答の指示を足す前の、Nova Lite の状態。`ask.py` は Lambda を直接呼ぶので、API Gateway と Cognito は通らない。「経過」の列は、AWS CLI の起動（約 1.5 秒）を含む。

## `python3 ../../lectures/07/ask.py --set basic --repeat 2 2>&1 | mask`

```text
開始: 2026-12-07 01:48:02 JST
関数: simplechat-chat
セット: basic（質問 5 件）× 2 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Hello | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=1 out=50 | stop=end_turn | dur=2686.2ms | init=340.3ms | mem=90MB | 共有=なし | 5.28s | Hello! How can I assist you today? If yo…
#02 | 桃太郎の話を3行で教えて | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=11 out=89 | stop=end_turn | dur=893.8ms | init=- | mem=90MB | 共有=なし | 2.49s | 昔、ある村に年頃の息子がいない老夫婦がいました。ある日、村に化け物退治の名人であ…
#03 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=6 out=512 | stop=max_tokens | dur=4472.4ms | init=- | mem=90MB | 共有=なし | 6.34s | Terraform は、インフラストラクチャをコードとして管理するためのオープン…
#04 | AWS Lambda の… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=12 out=512 | stop=max_tokens | dur=3139.7ms | init=- | mem=90MB | 共有=なし | 4.90s | AWS Lambda のコールドスタート（Cold Start）は、Lambda…
#05 | LLM 講座について教え… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=8 out=512 | stop=max_tokens | dur=4091.0ms | init=- | mem=90MB | 共有=なし | 5.60s | LLM（Master of Laws、法学修士）講座は、法学の分野で専門的な知識…
#06 | Hello | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=1 out=50 | stop=end_turn | dur=537.8ms | init=- | mem=90MB | 共有=なし | 2.06s | Hello! How can I assist you today? If yo…
#07 | 桃太郎の話を3行で教えて | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=11 out=67 | stop=end_turn | dur=761.5ms | init=- | mem=90MB | 共有=なし | 2.28s | 昔、ある村に桃太郎という少年が生まれました。彼は魔物退治に成長し、老爺から桃を授…
#08 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=6 out=512 | stop=max_tokens | dur=3466.9ms | init=- | mem=90MB | 共有=なし | 5.25s | Terraform は、インフラストラクチャをコードとして管理・展開するためのツ…
#09 | AWS Lambda の… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=12 out=453 | stop=end_turn | dur=2954.8ms | init=- | mem=90MB | 共有=なし | 4.70s | AWS Lambda のコールドスタート（Cold Start）とは、Lambd…
#10 | LLM 講座について教え… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=8 out=512 | stop=max_tokens | dur=3062.7ms | init=- | mem=90MB | 共有=なし | 4.57s | LLM（Master of Laws、法学修士）講座は、法律の専門的知識をさらに…

== まとめ（ExecutedVersion ごと） ==
v=$LATEST
  件数 10 / エラー 0 / コールドスタート 1
  Duration 中央値 3062.7ms（コールドスタートを除く） / 最大 4472.4ms
  トークン 中央値 入力 8 / 出力 482.5
  stop: end_turn=5 max_tokens=5
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Hello | 件数 2 | 出力トークン 中央値 50 | stop: end_turn=2 | 回答の文字数 中央値 207
桃太郎の話を3行で教えて | 件数 2 | 出力トークン 中央値 78 | stop: end_turn=2 | 回答の文字数 中央値 94.5
Terraform とは何ですか？ | 件数 2 | 出力トークン 中央値 512 | stop: max_tokens=2 | 回答の文字数 中央値 1023
AWS Lambda のコールドスタートとは何ですか？ | 件数 2 | 出力トークン 中央値 482.5 | stop: end_turn=1 max_tokens=1 | 回答の文字数 中央値 914.5
LLM 講座について教えて | 件数 2 | 出力トークン 中央値 512 | stop: max_tokens=2 | 回答の文字数 中央値 841
```

## `python3 ../../lectures/07/ask.py --set history 2>&1 | mask`

```text
開始: 2026-12-07 01:48:47 JST
関数: simplechat-chat
セット: history（質問 2 件）× 1 回
列: 番号 | 質問の先頭 | ExecutedVersion | 状態 | モデル | トークン | stop | Duration | Init | 最大メモリ | 共有ロール | 経過 | 回答の先頭
#01 | Terraform とは… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=6 out=512 | stop=max_tokens | dur=2500.1ms | init=- | mem=90MB | 共有=なし | 4.27s | Terraform は、インフラストラクチャをコードとして記述し、プログラミング…
#02 | いまの説明を、もっと短く… | v=$LATEST | 200 | us.amazon.nova-lite-v1:0 | in=535 out=247 | stop=end_turn | dur=1413.5ms | init=- | mem=90MB | 共有=なし | 3.13s | Terraform は、インフラストラクチャをコード化し、クラウドやオンプレミス…

== まとめ（ExecutedVersion ごと） ==
v=$LATEST
  件数 2 / エラー 0 / コールドスタート 0
  Duration 中央値 1956.8ms（コールドスタートを除く） / 最大 2500.1ms
  トークン 中央値 入力 270.5 / 出力 379.5
  stop: end_turn=1 max_tokens=1
  モデル: us.amazon.nova-lite-v1:0

== まとめ（質問ごと） ==
Terraform とは何ですか？ | 件数 1 | 出力トークン 中央値 512 | stop: max_tokens=1 | 回答の文字数 中央値 1048
いまの説明を、もっと短くまとめてください。 | 件数 1 | 出力トークン 中央値 247 | stop: end_turn=1 | 回答の文字数 中央値 457
```

## 集計（Claude が上の出力から計算）

- basic の 10 回の平均：入力 7.6 トークン、出力 326.9 トークン。Duration の平均は 2,606.7 ms（10 回）、コールドスタートを除く 9 回では 2,597.8 ms。
- 512 トークンで切れたのは、10 回のうち 5 回（Terraform 2/2、コールドスタート 1/2、LLM 講座 2/2）。
- LLM 講座は、2 回とも「LLM」を法学修士（Master of Laws）と読んだ。
- 最初の 1 回（Hello）は、Duration が 2,686.2 ms。2 回目の Hello（537.8 ms）より、ハンドラーの中で約 2.1 秒長かった。このほかに、Init Duration の 340.3 ms が加わる。
- history の 2 往復目の入力は 535 トークン。1 往復目（入力 6）より 529 増えた。1 往復目の出力（512）と、2 つの質問の文がほぼそのまま足されている。

## 公開範囲の確認（2026-12-07、`simplechat/terraform` で）

サインアップの試しのユーザー名には、届かないアドレス（example.com）を使った。

```text
$ curl -s -o /dev/null -w 'S3 direct: %{http_code}\n' "https://$(terraform output -raw website_bucket_name).s3.amazonaws.com/index.html"
S3 direct: 403
$ curl -s -o /dev/null -w 'API with fake token: %{http_code}\n' -X POST "$(terraform output -raw chat_api_endpoint)" -H 'Authorization: fake-token' -H 'Content-Type: application/json' -d '{"message":"hello"}'
API with fake token: 401
$ aws cognito-idp sign-up --client-id "$(terraform output -raw user_pool_client_id)" --username nobody@example.com --password 'Example-Passw0rd' 2>&1 | mask

aws: [ERROR]: An error occurred (NotAuthorizedException) when calling the SignUp operation: SignUp is not permitted for this user pool
$ aws cognito-idp describe-user-pool --user-pool-id "$(terraform output -raw user_pool_id)" --query 'UserPool.UserPoolTier' --output text
ESSENTIALS
```
