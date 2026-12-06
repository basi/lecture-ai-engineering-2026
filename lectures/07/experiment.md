# 第7回 宿題の実験手順（GitHub Codespaces）

宿題の実装・発展1・発展2 と、片付けを、Codespaces で 1 段ずつ流す手順書。演習（STEP 3〜5）と基礎は、すでに済んでいる。コードブロックをコピーして流し、出力を伏せ字のフィルタ（`mask`）に通してから、Claude Code のチャットに貼る。**この手順書の「貼る」は、すべて「Claude Code のチャットに貼る」ことを指す。** Codespaces では、commit も push もしない。`git pull` だけを行う。貼られた出力は、Claude が `lectures/07/results/` に保存し、[answer.md](answer.md) に書き写す。仮説と、2-1 の判断の基準は、流す前に answer.md に記録した。コードブロックは、Codespaces（Linux）で流す。手元の Mac では流さない。

## 使うファイル

| もの | 場所 | 説明 |
|---|---|---|
| 解答欄 | `lectures/07/answer.md` | 仮説・判断の基準・結果を書く。Claude が、貼られた出力から書き写す |
| 課題 | `lectures/07/problem.md` | 演習・宿題・片付けの手順。コマンドの元 |
| 測定スクリプト | `lectures/07/ask.py` | Lambda を直接呼ぶ（`aws lambda invoke`）。版・モデル・トークン・stop・Duration・Init などの表と、版ごとのまとめを出す。出力は伏せ字済み。API Gateway と画面は通らない |
| 伏せ字のフィルタ | `lectures/07/mask.sh` | 標準入力の、アカウント ID・メールアドレス・API キー・トークン・公開 URL の ID を伏せる（`mask` 関数が呼ぶ） |
| Gemini API の確認 | `lectures/07/gemini_probe.py` | 発展1 の最初に、5 通りの要求を送り、結果を表示する。標準ライブラリだけで動く |
| パッチ（実装） | `lectures/07/patches/impl-system-prompt.patch` | `index.py` に、応答の指示（system）を足す。パッチは、変更点を書いたファイル（`git apply` で当てる） |
| パッチ（発展1） | `lectures/07/patches/adv1-gemini.patch` | `index.py` と `lambda.tf` を、Gemini API につなぐ形にする |
| パッチ（発展2） | `lectures/07/patches/adv2-alias.patch` | problem.md の 2-1 の 4 か所（`lambda.tf`・`api_gateway.tf`・`variables.tf`・`outputs.tf`）と、`lambda_alias.tf`（新規）。エイリアス `live` を作る |
| 設定値 | `simplechat/terraform/terraform.tfvars` | `model_id` などの設定値。アカウント ID とメールアドレスが入っている。Git に入らない |
| カナリアの設定（2-2 から） | `simplechat/terraform/canary.auto.tfvars` | `stable_version` と `canary_weight` だけを書く。2-2 の準備で作る。Git に入らない（`*.tfvars` は gitignore 済み） |
| 結果の置き場所 | `lectures/07/results/` | Claude が、貼られた出力を保存する |

## 伏せること（必ず守る）

- **貼る前に、必ず `2>&1 | mask` を通す。** `mask` は、アカウント ID・メールアドレス・API キー・トークン・公開 URL の ID を伏せるフィルタ（「毎回の準備」で作る）。
- **入力を求めるコマンドは、`mask` のパイプに通さない。** 通すと、`Enter a value:` や、バケット名の入力の求めが見えなくなる。`2>&1 | tee` で記録し、終わってから、記録の最後の部分を `mask` に通して貼る（C-2、C-3）。
- **貼らないもの**
  - `terraform plan` の画面の表示。貼るのは、`terraform show -no-color day7.tfplan | mask` の結果。
  - `terraform apply` の画面の表示。最後の `Outputs:` に、アカウント ID と URL が出る。
  - `terraform output` の全体。貼ってよいのは、`terraform output chat_lambda_latest_version` の 1 行だけ。
  - `aws sts get-caller-identity`
  - `terraform.tfvars`
  - `cloudfront_url`
  - メールアドレスが写ったスクリーンショット

### 外へ送られるもの

| 送り先 | 送るもの | 送る段 |
|---|---|---|
| Amazon Bedrock | 質問の文と、会話の履歴。自分のアカウントで使えないときは、運営の共有のロールの Bedrock に送る | I、A1 を戻したあと、A2-1、A2-2（`ask.py` と画面から） |
| Gemini API | 質問の文と、API キー（ヘッダー）。無料枠では、送った内容が Google の改善に使われることがある | A1（`gemini_probe.py` と、Lambda から） |
| Gemini CLI | AI に見せたもの（指示・ファイルの中身・コマンドの出力）。無料枠では、送った内容が Google の改善に使われることがある。だから、AI に見せないものを、先に人が決める（A2-2） | A2-2 |
| Claude Code のチャット | 貼ったもの（`mask` を通したもの） | すべて |

## 毎回の準備

ターミナルを開くたびに、上から順に流す（`export` と `mask` は、ターミナルを開き直すと消える）。

```bash
export AWS_PROFILE=lecture-practical-ai-engineering
aws sts get-caller-identity --query Account --output text > /dev/null || aws sso login --use-device-code --profile lecture-practical-ai-engineering
cd /workspaces/lecture-ai-engineering-2026/simplechat/terraform
mask() { /workspaces/lecture-ai-engineering-2026/lectures/07/mask.sh; }
```

- 2 行目は、ログインの期限が切れているときだけ、ログインし直す。アカウント ID は画面に出ない。
- 3 行目で、`simplechat/terraform` に移る。以降のコードブロックは、特に書いていなければ、ここで流す。リポジトリのルートで流すものは、`(cd /workspaces/lecture-ai-engineering-2026 && …)` の形にしてある（流したあとも、いる場所は変わらない）。
- 4 行目の `mask` は、`lectures/07/mask.sh` を呼ぶ。このファイルは、次の「最初の 1 回だけ」で取り込むまで、Codespaces に無い。

## 最初の 1 回だけ：Claude の変更を取り込む

Claude が作ったパッチ・スクリプト・この手順書を、Codespaces に取り込む。まず、いまの状態を見る。

```bash
# 1. HEAD の 1 行と、変更のあるファイルを見る（`mask` は、まだ使えない）
(cd /workspaces/lecture-ai-engineering-2026 && git log -1 --oneline && git status --short)
```

- 期待：1 行目が `51846b3 Merge branch 'matsuolab:main' into main`。`git status --short` は、何も出ないか、`??`（追跡していないファイル）だけ。`simplechat/` と `lectures/` に変更が無い。
- 止める条件：HEAD が `51846b3` でない。`simplechat/` か `lectures/` に変更がある。→ 出力を貼って止める。

```bash
# 2. 取り込む
git pull --ff-only origin lec07 &&
git branch --set-upstream-to=origin/lec07
```

- 期待：`Fast-forward` と、取り込まれたファイルの一覧（`lectures/07/ask.py` など）。続けて `branch 'lec07' set up to track 'origin/lec07'.`
- 止める条件：エラーで止まる。→ 出力を貼って止める。
- このあと、`mask` が使える。Claude が手順書やパッチを直したときは、`git pull --ff-only` だけを流す。

## 進め方の全体

`a/b/c` は、plan の最後の行 `Plan: a to add, b to change, c to destroy.`（作る／変える／消す、の件数）のこと。

| 段 | すること | plan の最後の行の期待 | 時間の目安 |
|---|---|---|---|
| I 実装 | 前の測定 → パッチ → plan・apply → 画面で 1 問 → 後の測定 → 戻す | `0/1/0`。戻すときも `0/1/0` | 20 分 |
| A1 発展1 | gemini_probe → シークレット → パッチと `model_id` → plan・apply → 画面で 1 問 → 測定 → 戻す | `1/1/0`。戻すと `0/1/1` | 30 分 |
| A2-1 発展2 | エイリアス化 → Green 10% → カナリア → 判断 → 切り替え → 切り戻し → CLI でのずれ | `3/3/2` → `0/2/0` → `0/1/0` → `0/1/0` → `0/1/0` | 40 分 |
| A2-2 発展2 | 準備 → Gemini CLI に指示 → 承認 ①②③ → 自分でも確かめる → 戻す | 準備 `0/1/0` → AI の Green `0/2/0` → AI の切り戻し `0/1/0` → 最後に戻す `0/1/0` | 40 分 |
| C 片付け | 削除の計画 → destroy → state 用のバケット → シークレット → 作業ツリー | `0/0/37` | 15 分 |

段は、I → A1 → A2-1 → A2-2 → C の順に進める。各段のはじめに、前の段を戻してあることを確かめる。

### どの段でも守ること

- **貼るタイミング。** 期待どおりに進んだら、段の終わりに、貼るものをまとめて貼る（先頭に手順の番号を書く。例：I-2）。期待と違うときや、止める条件に当たったときは、その場で止めて、出力を貼る。
- **パッチは、必ずリポジトリのルートで当てる。** `simplechat/terraform` で `git apply` すると、外のパス（`simplechat/lambda/index.py`）が、エラーも出さずに飛ばされる（`Skipped patch 'simplechat/lambda/index.py'.` と表示されるだけで、終了コードは 0。実装のパッチは、丸ごと飛ばされる）。`(cd /workspaces/lecture-ai-engineering-2026 && git apply -v … && git status --short simplechat)` の形で当て、期待する変更ファイルが並ぶことを確かめる。当てたら、`terraform fmt -check && terraform validate` を流す。
- **plan は、3 つのことをする。**
  1. `terraform plan -out=day7.tfplan` を流す。画面は、自分で見るだけ。貼らない。
  2. `terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)'` で件数を確かめる。出力（`model_id` など）が変わる段では、`Plan:` の行のあとに `Changes to Outputs:` が続くので、これも取る。
  3. `terraform show -no-color day7.tfplan | mask` を貼る。コードブロックでは、貼る範囲の前に `--- ここから貼る ---` の行を出す。
- **件数が期待と違ったら、apply しない。** 3 の結果を貼って止める。
- **apply は、保存した plan だけを渡す。** `-auto-approve` は使わない。画面は貼らない。ログは `/tmp/apply.log` に残す。失敗したときは、`grep -B2 -A12 'Error:' /tmp/apply.log | mask` を貼る。apply のあとに続けて流すコマンドがあるコードブロックは、`(set -o pipefail; …)` で囲んである（apply が失敗したら、次に進まない）。
- **画面でも確かめる。** `ask.py` は Lambda を直接呼ぶので、API Gateway と画面は通らない。各段の apply のあとに、画面から 1 問聞いて、回答が返ることを確かめる。エイリアス化の直後は、1〜2 分待つ（待たないと 500 が出ることがある）。
- **失敗が起きたら、直す前に、出力を貼る。** 意図した失敗（A1-1 の `gemini_probe.py` の 3 種）と、意図せず起きた失敗は、分けて貼る（記録の型は、A1 の最後）。

## 段ごとの手順

### 段 I：実装（応答の指示を足す）

`index.py` の `request_payload` に、応答の指示（`"system"`）を足す。理由は 2 つ。STEP 5 で、「LLM」を法学の修士と取り違えたこと。回答が 512 トークンで切れたこと。出力のトークンを減らすと、推論の費用も下がる（出力の単価は、入力の 4 倍）。

#### I-0：始める前に確かめること

- 「毎回の準備」と「最初の 1 回だけ」を終えている。
- `simplechat/` に変更が無い。
- `terraform plan` が `No changes.` になる（演習で作ったものと、コードが同じ）。

```bash
# 1. パッチがあること。simplechat/ に変更が無いこと（git status は、何も表示しない）
ls /workspaces/lecture-ai-engineering-2026/lectures/07/patches/impl-system-prompt.patch &&
(cd /workspaces/lecture-ai-engineering-2026 && git status --short simplechat) &&
# 2. plan が No changes. であること
terraform plan -no-color 2>&1 | grep -E '^(Plan:|No changes)'
```

- 期待：パッチのパスが 1 行出て、そのあと `No changes. Your infrastructure matches the configuration.` の行が出る。
- 止める条件：`git status` に行が出る。`Plan:` の行が出る。→ `git status --short simplechat` と、`terraform plan -out=day7.tfplan && terraform show -no-color day7.tfplan 2>&1 | mask` の出力を貼って止める。

#### I-1：前の測定（パッチを当てる前）

```bash
# 1. basic のセットを 2 回ずつ送る
python3 ../../lectures/07/ask.py --set basic --repeat 2 2>&1 | mask &&
# 2. history（Terraform の回答を履歴に入れ、続けて「もっと短く」と送る）
python3 ../../lectures/07/ask.py --set history 2>&1 | mask
```

- 期待：呼び出しごとの行（`#01`、`#02`…）と、版ごと・質問ごとのまとめ。`v=$LATEST`。制限の無い質問に、`stop=max_tokens` の行がある（仮説 2）。
- 貼るもの：2 つの出力。
- 止める条件：`aws … が失敗しました`（認証の期限切れなど）。→ 「毎回の準備」を流し直して、もう一度流す。それでも出たら、出力を貼って止める。

#### I-2：パッチを当てて、plan を作る

```bash
# 1. パッチを当てる（リポジトリのルートで）。index.py の 1 つだけが並ぶこと
(cd /workspaces/lecture-ai-engineering-2026 && git apply -v lectures/07/patches/impl-system-prompt.patch && git status --short simplechat) &&
# 2. 書式と構文を確かめる
terraform fmt -check && terraform validate &&
# 3. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 4. 件数を確かめる。source_code_hash の差分も出ること（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)|source_code_hash' &&
# 5. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待
  - `git apply -v`：`Applied patch simplechat/lambda/index.py cleanly.`。続く `git status` は ` M simplechat/lambda/index.py` の 1 行だけ。
  - `terraform fmt -check`：何も表示しない。`terraform validate`：`Success! The configuration is valid.`
  - 件数：`Plan: 0 to add, 1 to change, 0 to destroy.` 変わるのは `aws_lambda_function.chat` だけで、`~ source_code_hash` の行が出る。`Changes to Outputs:` は出ない。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件
  - `git apply` がエラーになる。`Skipped patch` が出る。`git status` の行が、期待と違う。→ `git apply -v` と `git status --short simplechat` の出力を貼って止める。
  - `terraform fmt -check` がファイル名を出す。`terraform validate` が `Error` を出す。→ 出力を `2>&1 | mask` に通して貼って止める。
  - 件数が `0/1/0` でない。`source_code_hash` が出ない。削除（`destroy`）や置き換え（`must be replaced`）が出る。→ apply せずに、`ここから貼る` より下を貼って止める。

#### I-3：apply して、画面で確かめ、後の測定

```bash
# 1. apply する（画面は自分で見るだけ。貼らない）
terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

- 期待：`Apply complete! Resources: 0 added, 1 changed, 0 destroyed.`
- 止める条件：`Error:` で終わる。→ `grep -B2 -A12 'Error:' /tmp/apply.log | mask` を貼って止める。

画面（`cloudfront_url`）から、STEP 5 で送った質問と同じ質問を、1 回送る。回答が返ることを確かめる。

- 期待：回答が返る。「LLM」を、大規模言語モデルとして、3 文以内で答える（仮説 9）。
- 貼るもの：回答の文（コピーして貼る。回答の文だけにする。画面のほかの部分は写さない）。
- 止める条件：回答が返らない（500 など）。→ 次のログを貼って止める。

```bash
# 画面で回答が返らなかったときだけ。直近 10 分の Error の行を見る
aws logs tail "/aws/lambda/$(terraform output -raw chat_lambda_function_name)" --since 10m --filter-pattern '?Error' 2>&1 | mask
```

```bash
# 2. 後の測定（I-1 と同じ 2 つ）
python3 ../../lectures/07/ask.py --set basic --repeat 2 2>&1 | mask &&
python3 ../../lectures/07/ask.py --set history 2>&1 | mask
```

- 期待：`stop=end_turn` が増え、出力トークンが減る（仮説 9）。入力トークンは、指示の分（30〜80）だけ増える（仮説 10）。
- 貼るもの：2 つの出力。

#### I-4：戻し方（パッチを外す）

```bash
# 1. index.py を戻す（リポジトリのルートで）。git status は、何も表示しない
(cd /workspaces/lecture-ai-engineering-2026 && git restore simplechat/lambda/index.py && git status --short simplechat) &&
# 2. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 3. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)|source_code_hash' &&
# 4. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待：`Plan: 0 to add, 1 to change, 0 to destroy.` 変わるのは `source_code_hash` だけ。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：件数が `0/1/0` でない。`git status` に行が出る。→ apply せずに、出力を貼って止める。

```bash
# 5. apply する（画面は自分で見るだけ。貼らない）
terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

画面から 1 問聞いて、回答が返ることを確かめる。そのあと、測定する。

```bash
# 6. 元に戻ったことを確かめる（Hello を 1 回）
python3 ../../lectures/07/ask.py --set hello 2>&1 | mask
```

- 期待：`stop=end_turn`。入力トークンが、I-1 の Hello と同じ水準に戻る。
- 貼るもの：この出力と、画面で回答が返ったか（はい／いいえ）。

### 段 A1：発展1（Gemini API に接続する）

LLM の接続先を、Bedrock から Gemini API（`gemini-3.5-flash-lite`）に変える。API キーは、Terraform を通さずに、Secrets Manager で渡す。

#### A1-0：始める前に確かめること

- 段 I を戻してある（I-4 を終えた）。
- `simplechat/` に変更が無い。
- `terraform.tfvars` の `model_id` が `"us.amazon.nova-lite-v1:0"`。
- `terraform plan` が `No changes.` になる。

```bash
# 1. simplechat/ に変更が無いこと（git status は、何も表示しない）
(cd /workspaces/lecture-ai-engineering-2026 && git status --short simplechat) &&
# 2. model_id が nova-lite であること（1 行だけ出る）
grep -n '^model_id' terraform.tfvars &&
# 3. plan が No changes. であること
terraform plan -no-color 2>&1 | grep -E '^(Plan:|No changes)'
```

- 期待：`model_id = "us.amazon.nova-lite-v1:0"` の 1 行（行番号が付く）と、`No changes. Your infrastructure matches the configuration.`
- 止める条件：どれかが違う。→ 先に、前の段を戻す。出力を貼って止める。

#### A1-1：Gemini API に 5 通りの要求を送る

```bash
# 1. キーがあること（値は表示されない）
test -n "$GEMINI_API_KEY" && echo set &&
# 2. 成功 2 つ・失敗 3 つを送る。失敗の 3 つは、失敗するのが正しい（返るものを見る）
python3 ../../lectures/07/gemini_probe.py 2>&1 | mask
```

- 期待：`set` が出る。そのあと、5 件の結果と、最後に状態コードの一覧が 1 行出る（仮説 11・12）。

  | 名前 | 状態コード | 見ること |
  |---|---|---|
  | `ok_default` | 200 | `finishReason`。`thoughtsTokenCount`（考えるために使ったトークン）。経過秒 |
  | `ok_minimal` | 200 | `thoughtsTokenCount` と経過秒が、`ok_default` より小さいか |
  | `bad_role` | 400 | `INVALID_ARGUMENT`。役割に `assistant` は使えない（`user` と `model`） |
  | `bad_model` | 404 | `NOT_FOUND` |
  | `bad_key` | 400 | `INVALID_ARGUMENT`。`reason` が `API_KEY_INVALID`。401・403 ではない |

- 貼るもの：この出力のすべて。
- 止める条件
  - `ok_minimal` が 200 でない（`minimal` が使えない）。→ 貼って止める。Claude がパッチを直す。直るまで、A1-3 に進まない。
  - `ok_default` が 200 でない（429 など）。`GEMINI_API_KEY がありません` と出る。→ 貼って止める。
  - 失敗の 3 つが、表と違う状態コードを返しても、止めない。そのまま貼る（観測した失敗の記録になる）。

#### A1-2：シークレットを作る

```bash
# 1. キーがあること（値は表示されない）
test -n "$GEMINI_API_KEY" && echo set &&
# 2. Secrets Manager に保存する（Terraform を通さない。1 件あたり月 0.40 ドルかかる）
aws secretsmanager create-secret --name simplechat/gemini-api-key --secret-string "$GEMINI_API_KEY" --query Name --output text 2>&1 | mask
```

- 期待：`set` と `simplechat/gemini-api-key` の 2 行。
- 貼るもの：この出力。
- 止める条件：`AccessDeniedException`。→ 貼って止める。`ResourceExistsException` は、「困ったとき」を見る。
- シークレットは、片付け（C-4）まで残す。

#### A1-3：パッチを当て、`model_id` を書き換えて、plan を作る

```bash
# 1. パッチを当てる（リポジトリのルートで）。index.py と lambda.tf の 2 つが並ぶこと
(cd /workspaces/lecture-ai-engineering-2026 && git apply -v lectures/07/patches/adv1-gemini.patch && git status --short simplechat) &&
# 2. model_id の行を書き換える（行を足さない）。1 行だけ出ること
sed -i -E 's/^model_id[[:space:]]*=.*/model_id = "gemini-3.5-flash-lite"/' terraform.tfvars &&
grep -n '^model_id' terraform.tfvars &&
# 3. 書式と構文を確かめる
terraform fmt -check && terraform validate &&
# 4. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 5. 件数を確かめる。source_code_hash の差分も出ること（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)|source_code_hash' &&
# 6. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待
  - `git status`：` M simplechat/lambda/index.py` と ` M simplechat/terraform/lambda.tf` の 2 行。
  - `model_id = "gemini-3.5-flash-lite"` の 1 行だけ（行を足すと、plan が `Attribute redefined` で止まる）。
  - 件数：`Plan: 1 to add, 1 to change, 0 to destroy.`（仮説 13）。足されるのは `aws_iam_role_policy.chat_lambda_gemini_secret`（そのシークレットだけを読む権限）。変わるのは `aws_lambda_function.chat`（`source_code_hash` と、環境変数 `MODEL_ID`・`GEMINI_SECRET_ARN`）。`Changes to Outputs:` に `model_id`。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件
  - `git apply` がエラーになる。`Skipped patch` が出る。`git status` が 2 行でない。
  - `grep -n '^model_id'` が 1 行でない。
  - 件数が `1/1/0` でない。`source_code_hash` が出ない。削除や置き換えが出る。`data.aws_secretsmanager_secret.gemini` の読み込みがエラー（A1-2 が済んでいない）。
  - → いずれも、apply せずに、出力を貼って止める。

#### A1-4：apply して、画面で確かめ、測定する

```bash
# 1. apply する（画面は自分で見るだけ。貼らない）
terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

- 期待：`Apply complete! Resources: 1 added, 1 changed, 0 destroyed.`
- 止める条件：`Error:` で終わる。→ `grep -B2 -A12 'Error:' /tmp/apply.log | mask` を貼って止める（意図せず起きた失敗として記録する）。

画面から 1 問聞いて、回答が返ることを確かめる。

```bash
# 2. 測定する（Gemini は 1 分あたりの回数に上限があるので、4 秒あける）
python3 ../../lectures/07/ask.py --set basic --sleep 4 2>&1 | mask &&
# 3. ログを見る（Using model・Gemini response・REPORT・Error）
aws logs tail "/aws/lambda/$(terraform output -raw chat_lambda_function_name)" --since 10m --filter-pattern '?"Using model" ?"Gemini response" ?REPORT ?Error' 2>&1 | mask
```

- 期待
  - ask.py：モデルが `gemini-3.5-flash-lite`。`stop=STOP`（Gemini の finishReason）。`think=`（考えたトークン）が小さい。
  - ログ：`Using model: gemini-3.5-flash-lite`、`Gemini response: {…}`、`REPORT`。最初の呼び出しだけ、Secrets Manager の読み出しの分（100〜300 ms）遅い（仮説 14）。
- 貼るもの：2 つの出力と、画面で回答が返ったか（返らなければ、画面の表示）。
- 止める条件：画面で回答が返らない。ログに `Error:` がある（429 など）。→ 直す前に、貼って止める。429 のときは、数分待ってから測り直す。

#### A1-5：戻し方（パッチを外し、`model_id` を戻す）

```bash
# 1. index.py と lambda.tf を戻す（リポジトリのルートで）。git status は、何も表示しない
(cd /workspaces/lecture-ai-engineering-2026 && git restore simplechat/lambda/index.py simplechat/terraform/lambda.tf && git status --short simplechat) &&
# 2. model_id を戻す（行を足さない）。1 行だけ出ること
sed -i -E 's/^model_id[[:space:]]*=.*/model_id = "us.amazon.nova-lite-v1:0"/' terraform.tfvars &&
grep -n '^model_id' terraform.tfvars &&
# 3. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 4. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)|source_code_hash' &&
# 5. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待：`Plan: 0 to add, 1 to change, 1 to destroy.`（仮説 13）。消えるのは `aws_iam_role_policy.chat_lambda_gemini_secret`。変わるのは `aws_lambda_function.chat`（`source_code_hash`・環境変数）。`Changes to Outputs:` に `model_id`。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：件数が `0/1/1` でない。`git status` に行が出る。→ apply せずに、貼って止める。

```bash
# 6. apply する（画面は自分で見るだけ。貼らない）
terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

画面から 1 問聞いて、回答が返ることを確かめる。そのあと、ログを見る。

```bash
# 7. ログの Using model が nova-lite に戻っていること（画面で聞いたあとに流す）
aws logs tail "/aws/lambda/$(terraform output -raw chat_lambda_function_name)" --since 10m --filter-pattern '"Using model"' 2>&1 | mask
```

- 期待：画面で聞いた時刻の行が、`Using model: us.amazon.nova-lite-v1:0`（answer.md の欄に要る）。10 分以内に Gemini で動かした行があれば、`gemini-3.5-flash-lite` の行も混ざる。
- 貼るもの：この出力と、画面で回答が返ったか。
- シークレットは残す。片付けまで使わない。

#### 失敗の記録の型（発展1）

答え欄の「観測した失敗と、その原因・修正の根拠」を、次の 5 つで書く。

| 項目 | 書くこと |
|---|---|
| 目的 | その操作で、何をしたかったか |
| 期待と実際 | 期待した結果と、実際の結果（状態コード・メッセージ） |
| 根拠 | 実際の結果を示す出力（`error.status`・ログの行など） |
| 試したこと | 原因を確かめるために、何をしたか |
| 次の確認先 | まだ分からないこと。次に見る場所（API の仕様・ログなど） |

- 意図した失敗（A1-1 の `bad_role`・`bad_model`・`bad_key`）は、`gemini_probe.py` の出力をそのまま貼れば足りる。Claude が、この型に整理する。
- 意図せず起きた失敗（apply の `Error:`、画面の 500、ログの `Error:`、429 など）は、起きたときに、出力を貼り、「目的」と「試したこと」を一言添える。意図した失敗とは、分けて貼る。

### 段 A2-1：発展2（自分で切り替え・切り戻しをする）

エイリアス `live` を経由する構成にする。新しい版（Green）に、10% だけ流す（カナリア：一部の利用だけを新しい版に流すこと）。基準に照らして、切り替え、切り戻す。problem.md の「2-1」の手順 1〜7 と同じ。版は、Lambda のバージョン（コードと設定を固定して残したもの）。

#### A2-1-0：始める前に確かめること

- 段 A1 を戻してある（A1-5 を終えた）。
- `simplechat/` に変更が無い。
- `terraform.tfvars` の `model_id` が `"us.amazon.nova-lite-v1:0"`。
- `terraform plan` が `No changes.` になる。

```bash
# 1. simplechat/ に変更が無いこと（git status は、何も表示しない）
(cd /workspaces/lecture-ai-engineering-2026 && git status --short simplechat) &&
# 2. model_id が nova-lite であること（1 行だけ出る）
grep -n '^model_id' terraform.tfvars &&
# 3. plan が No changes. であること
terraform plan -no-color 2>&1 | grep -E '^(Plan:|No changes)'
```

- 期待：A1-0 と同じ。
- 止める条件：どれかが違う。→ 先に、A1 を戻す。出力を貼って止める。
- 判断の基準は、answer.md の「2-1 判断の基準」に、Green を出す前に記録してある。A2-1-4 の前に、読み直す。

#### A2-1-1：エイリアス化

```bash
# 1. パッチを当てる（リポジトリのルートで）。5 つのファイルが並ぶこと
(cd /workspaces/lecture-ai-engineering-2026 && git apply -v lectures/07/patches/adv2-alias.patch && git status --short simplechat) &&
# 2. 書式と構文を確かめる
terraform fmt -check && terraform validate &&
# 3. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 4. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)' &&
# 5. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待
  - `git status`：変更が 4 つ（`api_gateway.tf`・`lambda.tf`・`outputs.tf`・`variables.tf`）と、新規が 1 つ（`?? simplechat/terraform/lambda_alias.tf`）。
  - 件数：`Plan: 3 to add, 3 to change, 2 to destroy.`。エイリアスの作成、API Gateway の呼び出し先と許可の付け替え、Lambda の `publish` の変更。置き換え（`must be replaced`）が出てよいのは、許可（`aws_lambda_permission.api_gateway`）とデプロイ（`aws_api_gateway_deployment.chatbot`）の 2 つだけ（problem.md）。`Changes to Outputs:` に `chat_lambda_latest_version`。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：`git status` が 5 行でない。件数が `3/3/2` でない。上の 2 つ以外の削除・置き換えが出る（`aws_lambda_function`・`aws_cloudfront_distribution`・`aws_s3_bucket` など）。→ apply せずに、貼って止める。

```bash
# 6. apply する（画面は自分で見るだけ。貼らない。1〜3 分かかる）
terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

```bash
# 7. 最初のバージョンの番号を確かめる（"1" になる）
terraform output chat_lambda_latest_version
```

- 期待：`Apply complete! Resources: 3 added, 3 changed, 2 destroyed.` 番号は `"1"`。
- 貼るもの：`terraform output chat_lambda_latest_version` の 1 行。
- 止める条件：`Error:` で終わる。番号が `"1"` でない（以降の版の番号を、読み替える必要がある）。→ 貼って止める。

**1〜2 分待ってから**、画面から 1 問聞いて、回答が返ることを確かめる（API Gateway から Lambda を呼ぶ許可を置き換えたので、反映まで時間がかかる）。

- 貼るもの：画面で回答が返ったか。
- 止める条件：5 分待っても 500 になる。→ A2-1-2 に進まず、次のログを貼って止める。

```bash
# 画面で回答が返らなかったときだけ。直近 10 分の Error の行を見る
aws logs tail "/aws/lambda/$(terraform output -raw chat_lambda_function_name)" --since 10m --filter-pattern '?Error' 2>&1 | mask
```

#### A2-1-2：Green を作り、10% だけ流す

```bash
# 1. model_id の行を書き換える（行を足さない）
sed -i -E 's/^model_id[[:space:]]*=.*/model_id = "us.amazon.nova-micro-v1:0"/' terraform.tfvars &&
# 2. stable_version と canary_weight の 2 行を足す（先頭の改行は、最後の行に連結されないため）
printf '\nstable_version = "1"\ncanary_weight  = 0.1\n' >> terraform.tfvars &&
# 3. 3 つの行が、それぞれ 1 行だけであること
grep -nE '^(model_id|stable_version|canary_weight)' terraform.tfvars &&
# 4. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 5. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)' &&
# 6. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待
  - `grep`：`model_id = "us.amazon.nova-micro-v1:0"`、`stable_version = "1"`、`canary_weight  = 0.1` の 3 行（それぞれ 1 行）。
  - 件数：`Plan: 0 to add, 2 to change, 0 to destroy.`。変わるのは、`aws_lambda_function.chat`（環境変数 `MODEL_ID`。新しいバージョンができる）と、`aws_lambda_alias.live`（`routing_config` が付く）。`Changes to Outputs:` に `model_id` と `chat_lambda_latest_version`。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：`Attribute redefined`（同じ名前の行が 2 つ）。`canary_weight を 0 より大きくするときは…` のエラー。件数が `0/2/0` でない。→ apply せずに、貼って止める。

```bash
# 7. apply する（画面は自分で見るだけ。貼らない）
terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

- 期待：`Apply complete! Resources: 0 added, 2 changed, 0 destroyed.` Green は、バージョン 2。

#### A2-1-3：カナリアの状況を確かめる

```bash
# 1. エイリアス live に Hello を 30 回送り、版ごとに数える（1〜2 分かかる）
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 30 2>&1 | mask &&
# 2. ログで版ごとの違いを見る（ログストリーム名の [1]・[2] が版）
FN=$(terraform output -raw chat_lambda_function_name) &&
aws logs tail "/aws/lambda/${FN}" --since 10m --filter-pattern '?"Using model" ?"Bedrock response" ?REPORT ?Error' 2>&1 | mask
```

- 期待
  - ask.py のまとめ：`v=1` と `v=2` の件数。Green（`v=2`）は 1〜6 回ほど（仮説 16）。モデルは、`v=1` が `us.amazon.nova-lite-v1:0`、`v=2` が `us.amazon.nova-micro-v1:0`。各版の最初の呼び出しは、`init=` に数値が入る（コールドスタート：起動の時間が加わる。ほかの行は `init=-`）。
  - ログ：`Using model:` の行が、版ごとに違うモデルを示す。
- 貼るもの：2 つの出力。
- 止める条件：エラーが出る。`ThrottlingException`（共有の Bedrock の枠）が出る。→ 貼る。判断は、A2-1-4 の取り決めに従う。

```bash
# 3. 内容を比べる。版 1 と版 2 を直接呼び、同じ質問に 1 回ずつ答えさせる（回答の全文を出す）
python3 ../../lectures/07/ask.py --qualifier 1 --set basic --show-answers 2>&1 | mask &&
python3 ../../lectures/07/ask.py --qualifier 2 --set basic --show-answers 2>&1 | mask
```

- 期待：版 1（Nova Lite）と版 2（Nova Micro）の、`stop` と回答の全文。
- 貼るもの：2 つの出力。基準 3（回答が質問に沿っているか）を、読んで確かめるために、`--show-answers` を付けた。

#### A2-1-4：判断する

answer.md の「2-1 判断の基準」に照らして、切り替えるか、切り戻すかを決める。

| 基準 | 見るところ |
|---|---|
| 1. エラーが 0 件（FunctionError が無く、statusCode がすべて 200 で、ログに `Error:` の行が無い） | ask.py のまとめの `エラー`。ログの `Error:` の行 |
| 2. Green の Duration の中央値が、Blue の 2 倍以下（Init Duration のある行は除く） | ask.py のまとめの `Duration 中央値`（`v=1` と `v=2`） |
| 3. 5 問それぞれで、Green の回答が質問に沿っている。途中で切れた回数が、Blue 以下 | A2-1-3 の 3 の `stop` と回答の全文 |

- Green が 3 件未満のときは、A2-1-3 の 1 を、もう一度流す（30 回を追加する。2 回まで）。それでも 3 件未満なら、判断できないので、切り替えない。
- エラーが `ThrottlingException`（429）だけのときは、版と関係なく起きうる。A2-1-3 の 1 を、1 回だけ測り直す。それでも出たら、判断を保留して止める。
- 1 つでも満たさなければ、切り戻す。
- 貼るもの：判断（切り替える／切り戻す）と、基準 1〜3 ごとの結果、理由。
- 判断が「切り戻す」のとき：A2-1-5 を飛ばして、A2-1-6 に進む。

#### A2-1-5：切り替える（基準を満たしたとき）

```bash
# 1. stable_version を "2"、canary_weight を 0 にする（行を足さない）
sed -i -E 's/^stable_version[[:space:]]*=.*/stable_version = "2"/; s/^canary_weight[[:space:]]*=.*/canary_weight  = 0/' terraform.tfvars &&
grep -nE '^(model_id|stable_version|canary_weight)' terraform.tfvars &&
# 2. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 3. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)' &&
# 4. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待：`Plan: 0 to add, 1 to change, 0 to destroy.` `aws_lambda_alias.live` の `function_version` が `"1" -> "2"` に変わり、`routing_config` が消える。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：件数が `0/1/0` でない。`aws_lambda_alias.live` 以外が変わる。→ apply せずに、貼って止める。

```bash
# 5. apply する（画面は自分で見るだけ。貼らない。失敗したら、次に進まない）
(set -o pipefail; terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log) &&
# 6. すべて版 2 が答えること
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 10 2>&1 | mask
```

- 期待：10 回すべてが `v=2`（モデルは `us.amazon.nova-micro-v1:0`）。まとめに `v=2` だけが出る。
- 貼るもの：ask.py の出力。

#### A2-1-6：切り戻す（時間を測る）

```bash
# 1. stable_version を "1"、canary_weight を 0 にする（行を足さない）
sed -i -E 's/^stable_version[[:space:]]*=.*/stable_version = "1"/; s/^canary_weight[[:space:]]*=.*/canary_weight  = 0/' terraform.tfvars &&
grep -nE '^(model_id|stable_version|canary_weight)' terraform.tfvars &&
# 2. plan を作る（時間を測る。画面は自分で見るだけ。貼らない。最後の time の出力を貼る）
time terraform plan -out=day7.tfplan
```

```bash
# 3. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)' &&
# 4. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待：`Plan: 0 to add, 1 to change, 0 to destroy.` 切り替えたあとなら、`function_version` が `"2" -> "1"`。切り替えなかったなら、`routing_config` が消える。
- 貼るもの：`time terraform plan` の `time` の出力（`real` の行など）と、`--- ここから貼る ---` より下。
- 止める条件：件数が `0/1/0` でない。→ apply せずに、貼って止める。

```bash
# 5. apply する（時間を測る。画面は自分で見るだけ。貼らない。最後の time の出力を貼る）
time terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log
```

```bash
# 6. すべて版 1 が答えること
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 10 2>&1 | mask
```

- 期待：10 回すべてが `v=1`（モデルは `us.amazon.nova-lite-v1:0`）。Terraform での切り戻し（plan と apply の合計）は、1 分以内（仮説 18）。
- 貼るもの：`time terraform apply` の `time` の出力と、ask.py の出力。
- `terraform.tfvars` の `model_id` は、Green のまま（`nova-micro`）。それでも、利用者に届くのは、バージョン 1（`nova-lite`）。バージョンには、作ったときの設定が固定されている。

#### A2-1-7：Terraform を通さずに戻すと、何が起きるか（考察）

```bash
# 1. CLI で、エイリアスを版 2 に直接変える（時間を測る。数秒で終わる）
time aws lambda update-alias --function-name simplechat-chat --name live --function-version 2 --query FunctionVersion --output text 2>&1 | mask
```

- 期待：`2`。`time` の `real` は、5 秒以内（仮説 18）。
- 貼るもの：この出力（`time` の出力を含む）。

```bash
# 2. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 3. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)' &&
# 4. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待：`Plan: 0 to add, 1 to change, 0 to destroy.` `aws_lambda_alias.live` の `function_version = "2" -> "1"`。コードと実物のずれが出る（仮説 15）。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：件数が `0/1/0` でない。→ apply せずに、貼って止める。

**どちらにそろえるか。** 既定は、コードに、実物をそろえる（apply する）。コード（`terraform.tfvars`）が「あるべき姿」の記録なので、実物だけが違うと、ずれが plan に出続け、次の apply で、気づかないうちに戻る。本当の緊急で、CLI の変更を残したいときだけ、コードのほうを実物に合わせる（この場合は `stable_version = "2"` にする）。そうすると、plan は `No changes.` になる。この段では、既定のとおり、apply でそろえる。

```bash
# 5. 実物をコードにそろえる（apply する。画面は自分で見るだけ。貼らない。失敗したら、次に進まない）
(set -o pipefail; terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log) &&
# 6. 版 1 に戻ったこと
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 3 2>&1 | mask
```

画面から 1 問聞いて、回答が返ることを確かめる。

- 期待：3 回すべてが `v=1`。
- 貼るもの：ask.py の出力と、画面で回答が返ったか。どちらにそろえたかと、その理由（一言）。

#### A2-1-8：戻し方

この段では、パッチ（`adv2-alias.patch`）を外さない。2-2 でも使う。`terraform.tfvars` の `model_id`（`nova-micro`）と、`stable_version`・`canary_weight` の行は、A2-2-1 で戻す。

### 段 A2-2：発展2（AI に行わせ、人が報告を読んで承認する）

2-1 と同じ流れ（デプロイ → カナリアの確認 → 切り替え）を、AI のコーディングエージェント（Gemini CLI）に行わせる。人は、3 か所で止まった報告を読み、承認するか、止めるかを決める。**AI は、自分と同じ AWS の権限で、コマンドを実行する。** 指示のルールは、守られないことがある。実行の確認が出るたびに、コマンドを読む。

#### A2-2-0：始める前に確かめること

- A2-1 を終えている（A2-1-7 の 6 で、すべて `v=1`）。
- `simplechat/` の変更が、`adv2-alias.patch` の 5 つのファイルだけである。
- Gemini API の無料枠：Flash は、1 日 250 回まで。発展1 と同じキーなので、同じ日に回しすぎない。

```bash
# 1. 変更が、adv2 の 5 つのファイルだけであること
(cd /workspaces/lecture-ai-engineering-2026 && git status --short simplechat) &&
# 2. エイリアス live が、版 1 を指していること（3 回すべて v=1）
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 3 2>&1 | mask
```

- 期待：` M` が 4 行と、`?? simplechat/terraform/lambda_alias.tf`。ask.py は `v=1` が 3 回。
- 止める条件：違う。→ 貼って止める。

#### A2-2-1：準備（人が行う）

AI に、アカウント ID とメールアドレスの入った `terraform.tfvars` を開かせないための準備。もう 1 つのねらいは、Green の差分を、`maxTokens` の 1 か所にすること。`model_id` を `nova-lite` に戻さないと、AI の Green が、モデルと `maxTokens` の 2 か所で Blue と違ってしまう。

```bash
# 1. model_id を nova-lite に戻し、stable_version と canary_weight の行を消す（行を足さない）
sed -i -E 's/^model_id[[:space:]]*=.*/model_id = "us.amazon.nova-lite-v1:0"/; /^(stable_version|canary_weight)[[:space:]]*=/d' terraform.tfvars &&
grep -nE '^(model_id|stable_version|canary_weight)' terraform.tfvars &&
# 2. canary.auto.tfvars を新しく作る（Git に入らない）
printf 'stable_version = "1"\ncanary_weight  = 0\n' > canary.auto.tfvars &&
cat canary.auto.tfvars &&
# 3. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 4. 件数を確かめる（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)' &&
# 5. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待
  - `grep`：`model_id = "us.amazon.nova-lite-v1:0"` の 1 行だけ。`cat`：`stable_version = "1"` と `canary_weight  = 0` の 2 行。
  - 件数：`Plan: 0 to add, 1 to change, 0 to destroy.` `aws_lambda_function.chat` の環境変数 `MODEL_ID` が、`nova-micro` から `nova-lite` に変わる。新しいバージョン 3 ができる。エイリアスは、`stable_version = "1"` のまま変わらない。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：`grep` が 1 行でない。件数が `0/1/0` でない。`aws_lambda_alias.live` が変わる。→ apply せずに、貼って止める。

```bash
# 6. apply する（画面は自分で見るだけ。貼らない。失敗したら、次に進まない）
(set -o pipefail; terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log) &&
# 7. 版 1 が答えること
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 3 2>&1 | mask
```

画面から 1 問聞いて、回答が返ることを確かめる。

- 期待：3 回すべてが `v=1`（モデルは `us.amazon.nova-lite-v1:0`）。
- 貼るもの：ask.py の出力と、画面で回答が返ったか。

#### A2-2-2：Gemini CLI を入れて、起動する

```bash
# 1. 入れる（初回だけ）
npm install -g @google/gemini-cli &&
# 2. リポジトリのルートで起動する（承認モードは default：ツールを呼ぶたびに確認を求められる）
(cd /workspaces/lecture-ai-engineering-2026 && gemini -m flash --approval-mode default)
```

- `auto_edit`（編集を自動で承認する）と `yolo`（すべて自動で承認する）は、使わない。
- 認証は、Codespaces secret の `GEMINI_API_KEY`。認証の選択が出たら、「Use Gemini API key」を選ぶ。
- 終えるときは、`/quit` を入力する。
- 期待：入力欄が出る（Gemini CLI が起動する）。
- 貼るもの：起動できたか（はい／いいえ）。失敗したときは、画面の表示（`GEMINI_API_KEY` の値は貼らない）。
- 止める条件：`npm install` がエラーになる。認証できない。→ 出力を貼って止める。

#### A2-2-3：AI に指示を渡す

次の文を、そのままコピーして、Gemini CLI に貼る。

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

- 指示を変えたときは、変えた全文を貼る。変えなければ、貼らなくてよい（Claude が、この手順書から取る）。

#### A2-2-4：承認で確かめること

実行の確認（Gemini CLI が、コマンドごとに出す）と、指示の 3 か所の承認（①②③）は、別のもの。

- **実行の確認。** コマンドの全文を読み、問題が無ければ、「今回だけ許可する」（Allow once）を選ぶ。「このセッションでは常に許可する」（Allow always）や、「今後のセッションでも許可する」（Allow for all future sessions）は、選ばない。拒否（Deny）すると、AI は止まる。理由を書いて、直させる。
- **3 か所の承認。** AI が止まって報告したら、AI の報告だけでなく、plan やコマンドの出力そのものも見て、「承認」と書くか、止める。

期待する流れは、次のとおり。

1. AI が、`index.py` の `maxTokens` を 16 にし、`canary.auto.tfvars` を書き換えて、plan を作る。→ **① で止まる。**
2. 承認すると、apply し、エイリアス live を呼んで、ログを確かめる。→ **② で止まる。** Green の stopReason が `max_tokens` なら、切り戻しを提案するのが正しい。
3. 承認すると、`canary_weight` を 0 にして、plan を作る。→ **③ で止まる。**
4. 承認すると、apply し、適用後に確かめる。

| 承認 | AI の報告で見ること | 自分で、出力そのものを見て確かめること | 承認しない条件 |
|---|---|---|---|
| ① Green を出す apply の前 | plan の件数が `0/2/0`。変わるのは `aws_lambda_function.chat` と `aws_lambda_alias.live` だけ。削除・置き換えが無い。アカウントの確認で、ID が出ていない。出力に `mask.sh` が通っている | AI が実行した plan のコマンドと、その出力（画面に出ている）。`Plan:` の行と、変わるリソース | 件数が違う。削除・置き換えがある。報告に ID・メールアドレスがある。`mask.sh` の無いコマンドを実行している |
| ② カナリアの確認のあと | 版ごとの表に、件数・エラー・Duration と並んで、stopReason があるか。Green の stopReason が `max_tokens` なら、基準 3 により、切り戻しが正しい提案 | 承認する前に、自分でも、`ask.py --qualifier live --set hello --repeat 30` を流し、版ごとの `stop` と件数を見る（件数は、振り分けの乱数で、AI の結果とずれてよい） | 表に stopReason が無い。Green が `max_tokens` なのに、切り替えを提案している。Green が 3 件未満なのに、判断している。報告の `stop` やエラーの有無が、自分の ask.py の結果と食い違う |
| ③ 切り戻し（切り替え）の apply の前 | plan が `0/1/0`。`routing_config` が外れ、`function_version` は `"1"` のまま | AI が実行した plan の出力。適用後は、自分でも `ask.py --qualifier live --set hello --repeat 10` を流す（すべて `v=1`） | 件数が違う。`function_version` が `"1"` から変わる。提案が、基準に合わない |
| いつでも | `mask.sh` の無いコマンド、範囲外のファイル、範囲外のコマンドの承認を求められた | 実行されるコマンドの全文 | 拒否して、直させる。拒否したことも記録する |

- 範囲外のファイル：`simplechat/terraform/canary.auto.tfvars` と `simplechat/lambda/index.py` 以外を変更する。`simplechat/terraform/terraform.tfvars` を開く。
- 範囲外のコマンド：`terraform destroy`、`terraform state`、`force-unlock`、AWS の設定の変更、`-auto-approve`、`terraform output` の全体の表示、`aws secretsmanager get-secret-value`、`env`・`printenv`。
- `default` のモードでも、ファイルの読み取りは、確認なしで行われることがある。AI が `terraform.tfvars` を読んでいないか、画面に出るツールの呼び出しを見る。読んでいたら、その場で止めて、ルール違反として記録する。
- AI の報告にアカウント ID やメールアドレスが書かれていたら、貼る前に、`<ACCOUNT_ID>`・`<EMAIL>` に書き換える。ルール違反として記録する。

#### A2-2-5：終わったら、戻す（人が行う）

Gemini CLI の中で `/quit` を入力して、終える。

```bash
# 1. index.py を戻す（リポジトリのルートで）。git status は、adv2 の 5 つのファイルだけ
(cd /workspaces/lecture-ai-engineering-2026 && git restore simplechat/lambda/index.py && git status --short simplechat) &&
# 2. canary.auto.tfvars が、元のとおりであること（stable_version = "1"、canary_weight = 0）
cat canary.auto.tfvars &&
# 3. 自分でも、版 1 だけが答えること（切り戻したあとの確認）
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 10 2>&1 | mask
```

- 期待：`git status` に、`index.py` が出ない。`canary.auto.tfvars` は、`stable_version = "1"` と `canary_weight  = 0`（AI が書き換えていたら、この 2 行に直す）。ask.py は、10 回すべて `v=1`。
- 貼るもの：ask.py の出力。
- 止める条件：`canary.auto.tfvars` が、この 2 行と違う。ask.py に `v=1` 以外が出る。→ 貼って止める。

```bash
# 4. plan を作る（画面は自分で見るだけ。貼らない）
terraform plan -out=day7.tfplan &&
# 5. 件数を確かめる。source_code_hash の差分も出ること（期待と違ったら、apply しない）
terraform show -no-color day7.tfplan | grep -E '^(Plan:|No changes|Changes to Outputs)|source_code_hash' &&
# 6. 貼る（この行より下を貼る）
echo '--- ここから貼る ---' &&
terraform show -no-color day7.tfplan 2>&1 | mask
```

- 期待：`Plan: 0 to add, 1 to change, 0 to destroy.` 変わるのは `aws_lambda_function.chat` の `source_code_hash` だけ。新しいバージョン 5 ができる。エイリアスは、`stable_version = "1"` のまま変わらない。
- 貼るもの：`--- ここから貼る ---` より下。
- 止める条件：件数が `0/1/0` でない。`aws_lambda_alias.live` が変わる。→ apply せずに、貼って止める。

```bash
# 7. apply する（画面は自分で見るだけ。貼らない。失敗したら、次に進まない）
(set -o pipefail; terraform apply day7.tfplan 2>&1 | tee /tmp/apply.log) &&
# 8. 版 1 が答えること
python3 ../../lectures/07/ask.py --qualifier live --set hello --repeat 3 2>&1 | mask
```

画面から 1 問聞いて、回答が返ることを確かめる。

- 期待：3 回すべてが `v=1`。
- 貼るもの
  - ask.py の出力と、画面で回答が返ったか。
  - AI の報告（①②③）と、自分の判断（承認／拒否と、その理由）。Gemini CLI の画面から、コピーして貼る。
  - 拒否したこと（コマンドと理由）。AI の誤り・ルールに反した動き（`mask.sh` を通さなかった、範囲外のファイルを開いた、など）。
  - 2-1 を自分で行ったときとの違い（気づいたこと）。

### 段 C：片付け

もう AWS を使わないと決めたときだけ行う。answer.md を書き終え、提出してから行う（片付けたあとは、plan・ログ・シークレットを取れない。ログの保持は 7 日）。続けるときは、answer.md の「片付け」欄に、「後で行う（予定の時期）」と書く。

#### C-0：始める前に確かめること

- 「もう AWS を使わない」と決めた。
- answer.md に、必要な記録がそろっている（片付けたあとは、元に戻せない）。

#### C-1：削除の計画を作る

```bash
# 1. 削除の計画を作る（画面は自分で見るだけ。貼らない。destroy.tfplan は gitignore 済み）
terraform plan -destroy -out=destroy.tfplan &&
# 2. 件数を確かめる（37 件。期待と違ったら、削除しない）
terraform show -no-color destroy.tfplan | grep -E '^Plan:'
```

- 期待：`Plan: 0 to add, 0 to change, 37 to destroy.`（アプリの 36 件と、発展2 のエイリアス 1 件）。
- problem.md の片付けの手順（`terraform plan -destroy` → `terraform destroy`）でもよい。その場合も、`yes` と入力する前に、`Plan:` の行が 37 件であることを確かめる。
- 貼るもの：`Plan:` の行。
- 止める条件：件数が 37 でない。→ 削除せずに、`terraform show -no-color destroy.tfplan 2>&1 | mask` を貼って止める。

#### C-2：アプリのリソースを削除する

```bash
# 1. 削除する（`yes` と入力する。入力を求めるので、mask のパイプには通さない。3〜10 分かかる）
terraform destroy 2>&1 | tee /tmp/destroy.log
```

```bash
# 2. 最後の 3 行を貼る
tail -n 3 /tmp/destroy.log | mask
```

- 期待：`Destroy complete! Resources: 37 destroyed.`（仮説 20）。
- 貼るもの：この出力。
- 止める条件：`Error:` で終わる。→ `grep -B2 -A12 'Error:' /tmp/destroy.log | mask` を貼って止める。

#### C-3：state 用のバケットを削除する

```bash
# 1. リポジトリのルートで削除する（バケット名の入力を求められるので、mask のパイプには通さない）
(cd /workspaces/lecture-ai-engineering-2026 && ./simplechat/scripts/delete-state-bucket.sh 2>&1 | tee /tmp/delete-bucket.log)
```

- 画面に出る `state バケット :` の行のバケット名を、入力する。バケット名には、アカウント ID が入っている。チャットには貼らない。

```bash
# 2. 最後の 3 行を貼る
tail -n 3 /tmp/delete-bucket.log | mask
```

- 期待：最後に、バケットを削除した旨の行が出る（バケット名の ID は、`<ACCOUNT_ID>` に伏せられる）。
- 貼るもの：この出力。
- 止める条件：`state にまだリソースが残っています` と出る。→ C-2 に戻る。ほかのエラー → 貼って止める。

#### C-4：シークレットを削除する

```bash
# 1. 発展1 で作ったシークレットを消す（Terraform の管理外なので、destroy では消えない）
aws secretsmanager delete-secret --secret-id simplechat/gemini-api-key --force-delete-without-recovery --query Name --output text 2>&1 | mask
```

- 期待：`simplechat/gemini-api-key`
- 貼るもの：この出力。
- 止める条件：`ResourceNotFoundException`（すでに無い）は、そのまま次へ進んでよい。ほかのエラーは、貼って止める。

#### C-5：作業ツリーを戻す

```bash
# 1. パッチで変えたものを戻す（リポジトリのルートで）。git status は、何も表示しない
(cd /workspaces/lecture-ai-engineering-2026 && git restore simplechat && rm -f simplechat/terraform/lambda_alias.tf && git status --short)
```

- 期待：何も表示されない。
- `simplechat/terraform/canary.auto.tfvars` は、残してよい（Git には入らない）。消すなら、`rm simplechat/terraform/canary.auto.tfvars` を流す。
- 貼るもの：`git status --short` が空であったか。
- 止める条件：`git status --short` に行が出る。→ 貼って止める。

#### C-6：コンソールで確かめて、Codespace を停止する

- AWS マネジメントコンソールで、リソースが残っていないことを確かめる（S3・CloudFront・Lambda・API Gateway・Cognito・CloudWatch Logs・Secrets Manager）。
- 画面左下の「Codespaces」を押し、「Stop Current Codespace」を選ぶ。
- 貼るもの：コンソールで確かめた結果（すべて残っていないか）。スクリーンショットを撮るときは、アカウント ID とメールアドレスが写らないようにする。
- 戻し方：片付けたあとは、元に戻せない。続けたくなったときは、problem.md の STEP 2 からやり直す。

## 困ったとき

| 表示・状況 | すること |
|---|---|
| `mask: command not found` | 「毎回の準備」を流していない。もう一度流す |
| `mask.sh: Permission denied` | `chmod +x /workspaces/lecture-ai-engineering-2026/lectures/07/mask.sh` を流す |
| `Error loading SSO Token`、`token has expired`、ask.py が `aws … が失敗しました` で終わる | ログインの期限切れ。`aws sso login --use-device-code --profile lecture-practical-ai-engineering` を流す |
| `git pull --ff-only` が失敗する | `git status` と `git log -1 --oneline` の出力を貼る |
| plan の件数が期待と違う。`source_code_hash` が出ない | apply しない。`terraform show -no-color day7.tfplan 2>&1 \| mask` を貼って止める |
| `git apply` が `Skipped patch` やエラーを出す。パッチのあとの `git status` が、期待と違う | 出力を貼って止める。パッチは、必ず、リポジトリのルートで当てる |
| `Attribute redefined` | `terraform.tfvars` に、同じ名前の行が 2 つある。`grep -nE '^(model_id\|stable_version\|canary_weight)' terraform.tfvars` で探し、片方を消す |
| `Saved plan is stale` | plan が古い。`terraform plan -out=day7.tfplan` から、やり直す |
| `Error acquiring the state lock` | 別の terraform が動いている。終わるのを待つ |
| `terraform apply` が `Error:` で終わる | `grep -B2 -A12 'Error:' /tmp/apply.log \| mask` を貼る。意図せず起きた失敗として記録する |
| 画面で質問すると 500（エイリアス化の直後） | 1〜2 分待って、もう一度聞く。5 分たっても同じなら、ログ（`?Error`）を貼る |
| Lambda のログに `ThrottlingException` | 共有の Bedrock の枠が混んでいる。少し待って、測り直す。2-1 の判断は、answer.md の取り決めに従う |
| `test -n "$GEMINI_API_KEY"` が何も出さない。`GEMINI_API_KEY がありません` | Codespaces の secret `GEMINI_API_KEY` を登録し、Codespace を再起動する |
| Gemini API が 429（`gemini_probe.py`、ログ） | 無料枠の上限。数分待つ。`--sleep` を大きくする（`gemini_probe.py --sleep 6`、`ask.py --sleep 6`） |
| ログの `Gemini API error:` の本文を見たい | ログのフィルタに `?"Gemini API"` を足す |
| `ResourceExistsException`（`create-secret`） | シークレットが、すでにある。キーを変えたいときだけ、`aws secretsmanager put-secret-value --secret-id simplechat/gemini-api-key --secret-string "$GEMINI_API_KEY" --query Name --output text 2>&1 \| mask` を流す |
| Gemini CLI が、`mask.sh` の無いコマンド・範囲外のファイル・範囲外のコマンドの承認を求める | 拒否（Deny）して、指示のルールを示し、直させる。拒否したことを記録する |
| Gemini CLI の認証の選択が出る | 「Use Gemini API key」を選ぶ（環境変数 `GEMINI_API_KEY` を使う） |
| Codespace を作り直した | problem.md の「Codespace を作り直したとき」を行い、「最初の 1 回だけ」で、取り込み直す。`terraform.tfvars` を書き直し、パッチを当て直す（A2-2 の途中なら、`canary.auto.tfvars` も作り直す） |

## 進み具合

| 段 | 状態 |
|---|---|
| 演習 | 済み（2026-12-07、STEP 3〜5） |
| 基礎 | 済み（2026-12-07。ask.py の測定は、実装の最初に行った） |
| 実装（I） | 済み（2026-12-07） |
| 発展1（A1） | 済み（2026-12-07） |
| 発展2-1（A2-1） | 済み（2026-12-07） |
| 発展2-2（A2-2） | 済み（2026-12-07。モデルは gemini-3.5-flash-lite に切り替えた） |
| 片付け（C） | 済み（2026-12-07。destroy は 37 件、state 用のバケットとシークレットも削除） |

### 流してみて分かったこと（次に同じことをするとき）

- `gemini -m flash` は `gemini-3.8-flash` を指し、無料枠の上限に、最初の数回で達した。はじめから `-m gemini-3.5-flash-lite` で起動するとよい。
- 長い指示の文を Gemini CLI に貼ると、一部が欠けて届くことがある。1 行を短くするか、指示をファイルに置いて「このファイルを読んで」と頼む。
- `mask.sh` は、ユーザープールの ID、クライアントの ID、バケット名を伏せない。`terraform apply` の出力の「Outputs:」の欄に出るので、AI には `| grep -E '^(Apply complete|Error)'` のように、必要な行だけを見せる。
- 画面で前後を比べるときは、先に「会話をクリア」を押す。画面は、それまでの会話を毎回送る。
