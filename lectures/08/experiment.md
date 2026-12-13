# 第8回 宿題の実験手順（GitHub Codespaces）

演習（STEP 1〜3）と、宿題の基礎・実装・発展を、Codespaces と GitHub の画面（自分の fork）で 1 段ずつ流す手順書。**この手順書の「貼るもの」は、すべて「Claude Code のチャットに貼る」ものを指す。** 仮説と、基礎の判断の基準は、流す前に [answer.md](answer.md) に記録した（期待の行の「仮説 N」は、その番号）。ゲートの出力は、tee で `lectures/08/results/` に残し、段ごとにまとめて push する。チャットに貼るのは、「貼るもの」だけでよい。コードブロックは、Codespaces（Linux）で流す。手元の Mac では流さない。

## 使うファイル

| もの | 場所 | 説明 |
|---|---|---|
| ゲート | `app/gate.py` | 段階0（テスト）と段階1（退行ケース）。実装の段で、Claude がルールを 1 つ足す |
| 退行ケース・設定・ベースライン | `data/eval/lec08_regression.jsonl`・`lec08_gate.json`・`lec08_baseline.json` | 読むだけ |
| エージェント | `app/agent.py` | STEP 2 と発展で 1 行消す。lec08 には commit しない |
| run の書き出し | `lectures/08/runs.py` | MLflow の記録を `results/runs.json` に書き、表にする |
| 記録 | `lectures/08/results/` | tee の出力と `runs.json` |
| ワークフローの雛形 | `lectures/08/gate.yml` | 発展で `.github/workflows/gate.yml` に写す |

## 伏せること・外へ送られるもの

- ゲートの出力に API キーは出ない。それでも、commit の前に毎回 `grep -rn "AIza" lectures/08/results || echo "OK: キーなし"` を流す（2-4 と 3-4 に入れてある）。
- API キーは、チャットにも画面のスクリーンショットにも出さない。

### 外へ送られるもの

| 送り先 | 送るもの |
|---|---|
| Gemini API | 退行ケースの質問、指示文、検索で取得した本文（第1〜3回の講義資料の一部） |
| GitHub | push した results（回答の全文を含む）、Actions の実行ログ（キーは `***` で伏せられる） |

## 毎回の準備（ターミナルを開くたび）

ターミナルを開くたびに、上から順に流す（`set` と `export` は、ターミナルを開き直すと消える）。

```bash
cd /workspaces/lecture-ai-engineering-2026
set -o pipefail            # tee を通しても、ゲートの終了コードが echo "exit=$?" に残る
export PYTHONUNBUFFERED=1  # tee を通しても、表示が遅れず、順番も崩れない
```

## 進め方の全体

| 段 | すること | 期待 | 時間の目安 | モデル応答 |
|---|---|---|---|---|
| 0 準備 | lec08 に切り替え、MLflow を取得する | `3.18.0` | 5 分 | 0 |
| 1 演習 | STEP 1〜3 | 合格 → 不合格 → 合格 | 20 分 | 約 20 回 |
| 2 基礎 | 既定モデルと予備モデルで 3 回ずつ | 9/9 と 8/9 以上 | 15 分 | 約 42 回（予備モデルで約 21 回） |
| （Claude） | 実装を push する | — | 数分 | 0 |
| 3 実装 | ルールを足したゲート | p.99 で `False`、3 件合格 | 10 分 | 約 7 回 |
| 4 発展 | Actions で PR を止める | ✗ → ✓、改ざんで ✓ | 40 分 | CI で約 25 回 |
| 5 片付け | MLflow と Codespaces を止める | — | 5 分 | 0 |

合計は既定モデルで約 75 回、予備モデルで約 21 回。1 日の上限（RPD 500）に収まる。

### どの段でも守ること

- コマンドは、リポジトリの一番上で流す。
- **`git add -A` は使わない。** `git add lectures/08/results` のように、場所を指定する。
- **STEP 2 の `app/agent.py` の変更は、commit しない。** STEP 3 で戻す。
- 不合格や `exit=` が期待と違っても、出力は消さない。やり直すときは、ファイル名と run の名前を変える（例：`step1-2.txt`、`--name STEP1-2`）。
- 止める条件に当たったら、出力を貼って止める。
- Claude が lec08 に push するのは、段 2 の後（実装）と、段 4 の後（記録）だけ。

## 段ごとの手順

### 段 0：準備

#### 0-1：始める前に確かめること

```bash
git status --short
```

- 期待：何も出ないか、`??` の行だけ。
- 止める条件：` M` の行が出る（前の回の変更が残っている）。→ 貼って止める。

#### 0-2：lec08 に切り替える

```bash
git fetch origin
git switch lec08
git pull --no-rebase
uv sync --frozen
uv run --with mlflow==3.18.0 python -c "import mlflow; print(mlflow.__version__)"
```

- 期待：最後に `3.18.0`（初回は 40 秒ほど）。
- 貼るもの：最後の行。

記録の置き場所を作る（すでにあれば、何も起きない）。

```bash
mkdir -p lectures/08/results
```

#### 0-3：API キーがあるか確かめる

```bash
test -n "$GEMINI_API_KEY" && echo "OK: キーあり" || echo "NG: キーなし"
```

- 期待：`OK: キーあり`。
- 止める条件：`NG` が出る。→ 第1回の手順で Codespaces secret を登録し、Codespaces を再起動する。

### 段 1：演習（STEP 1〜3）

手順は、[problem.md](problem.md) の STEP 1〜3 と同じ。出力を tee で残すために、コマンドの形を少し変えてある。ここでは push しない。段 2 の 2-4 で、段 1 と段 2 の結果をまとめて push する。

#### 1-1：STEP 1 ゲートを通す

```bash
uv run --with mlflow==3.18.0 python -m app.gate --name STEP1 2>&1 | tee lectures/08/results/step1.txt; echo "exit=$?" | tee -a lectures/08/results/step1.txt
```

- 期待：`33 passed`、「ベースラインから変わったもの: 行動（ツール）」（仮説 1）、3 件とも合格（仮説 2）、`exit=0`。「行動（ツール）」と出るのは、main に残る第3回のツール 2 つのため（problem.md のとおり、そのまま進める）。
- 貼るもの：`[段階0]` の下の 2 行（`passed` の行と、「ベースラインから変わったもの」の行）、`[判定]` の行、`exit=` の行。
- 止める条件
  - 段階0 でテストが落ちる。→ 全部貼って止める。
  - 不合格のケースがある。→ 「回答の冒頭」を見て、`step1-2.txt` と `--name STEP1-2` で、もう 1 回だけ流す。また不合格なら、貼って止める。
  - `exit=2`。→ 1 分待って、1 回やり直す。それでも `exit=2` なら、貼って止める。

#### 1-2：MLflow の画面を開く（新しいターミナル）

パネル右上の ＋ で新しいターミナルを開き、次を流す。サーバーは動き続けるので、以後のコマンドは元のターミナルで流す。

```bash
cd /workspaces/lecture-ai-engineering-2026
uv run --with mlflow==3.18.0 mlflow server --backend-store-uri sqlite:///.cache/mlflow/mlflow.db --port 5000
```

1. `Uvicorn running on` が出たら、右下の通知の「ブラウザーで開く」を押す（通知が消えたら、「ポート」タブの 5000 の地球アイコン）。
2. `lec08-gate` を開き、左上のモードを Model training にして、Runs で `STEP1` を開く。
3. Parameters に model・model_version・instructions_sha・tools_sha・index_sha・rag_top_k・eval_set、Metrics に pass_rate・citation_rate・requests_per_question・latency_sec があることを見る。
4. Traces タブで 1 行開き、Spans の `search_materials` を選び、Outputs に `"lecture"` と `"page"` があることを見る。

- 貼るもの：なし（1-4 でまとめて貼る）。

#### 1-3：STEP 2 出典の指示を消して、ゲートで止める

1. エディターで `app/agent.py` を開き、`INSTRUCTIONS` の中の次の 1 行（43 行目）を消して保存する。

```text
- 根拠ごとに「第N回・PDF p.N」を付ける。資料に記載された例・誤答・過去の仕様を区別する。
```

2. 消すのは、この 1 行だけ。「根拠ごとに「第N回・PDF p.N」を付ける」だけで探すと、54 行目（`TREE_INSTRUCTIONS`）と 64 行目（`GRAPH_INSTRUCTIONS`）にも当たる。消すのは、`INSTRUCTIONS = """\` の中の 43 行目（行の終わりが「過去の仕様を区別する。」）だけ。
3. 次を流す。

```bash
git diff --stat app/agent.py | tee lectures/08/results/step2.txt
uv run pytest -q 2>&1 | tail -1 | tee -a lectures/08/results/step2.txt
uv run --with mlflow==3.18.0 python -m app.gate --name 出典の指示なし 2>&1 | tee -a lectures/08/results/step2.txt; echo "exit=$?" | tee -a lectures/08/results/step2.txt
```

- 期待：`1 file changed, 1 deletion(-)`、`33 passed`、「ベースラインから変わったもの: 指示、行動（ツール）」、3 件とも 出典 ✗・根拠の回 ✗・検索 ✓・検索エラーなし ✓、`exit=1`（仮説 4）。
- 貼るもの：`git diff --stat` の行、`[段階0]` の下の 2 行、`[判定]` の行、`exit=` の行。
- 止める条件：diff が `1 deletion` でない。→ `git restore app/agent.py` で戻して、消し直す。合格のケースがあっても、止めない（結果として記録する）。

#### 1-4：STEP 2 原因を MLflow で切り分ける

1. Runs で `STEP1` と `出典の指示なし` にチェックを入れて Compare を押し、Parameters と Metrics の表を見る。
2. `出典の指示なし` の run の Traces で 1 件開き、`search_materials` の Outputs を見る。

- 期待：`search_materials` の Outputs に `"page"` がある（仮説 5。3 件とも空でないかは、Claude が記録から確かめる）。
- 貼るもの：自分の言葉で、次の 2 行。

```text
Compare で値が違った Parameters：
search_materials の出力に "page" があったか：
```

#### 1-5：STEP 3 元に戻して、ゲートを通す

```bash
git restore app/agent.py
git diff --stat app/agent.py
uv run --with mlflow==3.18.0 python -m app.gate --name 元に戻した 2>&1 | tee lectures/08/results/step3.txt; echo "exit=$?" | tee -a lectures/08/results/step3.txt
```

- 期待：`git diff --stat` は、何も出ない。指示が `b922c00126d0` に戻り、変わったものは「行動（ツール）」だけ、3 件とも合格、`exit=0`（仮説 6）。
- 貼るもの：`[条件]` の行、`[段階0]` の下の 2 行、`[判定]` の行、`exit=` の行。
- 止める条件：1-1 と同じ（やり直すときは、`step3-2.txt` と `--name 元に戻した-2`）。

### 段 2：基礎（予備のモデルで、同じゲートを 3 回まわす）

講師のベースラインは、ツール 1 つのエージェントで測ったもの。予備のモデルと公平に比べるため、同じエージェント（ツール 3 つ）と同じ回数で、既定のモデルも測る。どちらも、不合格があってもやり直さない（やり直すと、ばらつきが記録に残らない）。

#### 2-1：既定のモデルで 3 回

```bash
uv run --with mlflow==3.18.0 python -m app.gate --repeat 3 --name 既定モデル 2>&1 | tee lectures/08/results/basic_default.txt; echo "exit=$?" | tee -a lectures/08/results/basic_default.txt
```

- 期待：9 件とも合格（仮説 7）、`exit=0`。1〜3 分（レート制限で待つと、もっと長くなる）。「レート制限に達しました」と出ても、ゲートが 30 秒待って続ける。
- 貼るもの：`[集計]` から最後まで。
- 止める条件：`exit=2`。→ 1 分待って、1 回やり直す（`basic_default-2.txt`、`--name 既定モデル-2`）。また 2 なら、貼って止める。

#### 2-2：予備のモデルで 3 回

```bash
AIE_MODEL=gemini-3.1-flash-lite uv run --with mlflow==3.18.0 python -m app.gate --repeat 3 --name 予備モデル 2>&1 | tee lectures/08/results/basic_backup.txt; echo "exit=$?" | tee -a lectures/08/results/basic_backup.txt
```

- 期待：`[条件]` のモデルが `gemini-3.1-flash-lite`、「ベースラインから変わったもの: モデル、行動（ツール）」、9 件中 8 件以上が合格（仮説 8）。
- 貼るもの：`[条件]` の行、`[集計]` から最後まで。
- 止める条件：`exit=2`。→ 貼って止める（モデル名の誤りや提供終了なら、ここで分かる）。不合格では、止めない（それ自体が結果）。

#### 2-3：MLflow で比べる（見るだけ）

Runs で `STEP1`・`既定モデル`・`予備モデル` にチェックを入れて、Compare を押す。model、model_version、pass_rate、citation_rate、requests_per_question、input_tokens、output_tokens、latency_sec、latency_sec_median、latency_sec_max を見る。この数値は、仮説 3（STEP 1 の input_tokens）・9（requests_per_question）・10（latency_sec_median と latency_sec_max）・11（model_version）の照合に使う。仮説 12 の判断は、answer.md の「基礎の判断の基準」に当てて、Claude が行う。

- 貼るもの：なし（数値は runs.json から Claude が読む）。

#### 2-4：書き出して push する

結果を書き出し、キーが無いことを確かめる。

```bash
uv run --with mlflow==3.18.0 python lectures/08/runs.py export
grep -rn "AIza" lectures/08/results || echo "OK: キーなし"
```

- 期待：`[export] … 件の run を …` と表、`OK: キーなし`。
- 止める条件：grep で行が出る。→ commit せずに止める。出た行には、キーが写っている。行は貼らず、ファイル名だけを知らせる。

`OK: キーなし` を確かめてから、commit して push する。

```bash
git add lectures/08/results
git commit -m "Lecture 08: Add results of the exercise and the basic level"
git push
```

- 貼るもの：export の表と、push の最後の行。
- 止める条件：push が rejected。→ `git pull --no-rebase` の後に、もう一度 `git push`。

ここで Claude に知らせる。Claude が実装を push するまで待つ。

### 段 3：実装（ゲートにルールを 1 つ足す）

Claude が足したルール（回答に書いた出典のページが、検索で取得したページに含まれるか。名前は `cited_pages_retrieved`、表示名は「出典のページ」）を取り込み、ゲートで確かめる。保存した回答（演習と基礎の 24 件）への、ルールのかけ直し（仮説 14）は、Claude が行う。

#### 3-1：Claude の変更を取り込む

```bash
git pull --no-rebase
git log --oneline -3
uv run pytest -q 2>&1 | tail -1
```

- 期待：`git log` の先頭近くに `Lecture 08: Add the cited-pages rule to the gate`。テストは、33 より多い数が passed。

#### 3-2：確かめるコマンド（スライドの手順 4）

problem.md の「実装の進め方」の手順 4 と同じコマンド。

```bash
{ uv run python -c "from app.gate import check_answer; print(check_answer('固定します（第2回・PDF p.52）', ['search_materials'], [], 2, {(2, 52)}))"
  uv run python -c "from app.gate import check_answer; print(check_answer('固定します（第2回・PDF p.99）', ['search_materials'], [], 2, {(2, 52)}))"; } 2>&1 | tee lectures/08/results/impl_checks.txt
```

- 期待：1 行目は、5 つとも `True`。2 行目は、`'cited_pages_retrieved': False` で、ほかの 4 つは `True`（仮説 13）。
- 貼るもの：2 行とも。

#### 3-3：ゲートを実行する

```bash
uv run --with mlflow==3.18.0 python -m app.gate --name ルールを追加 2>&1 | tee lectures/08/results/impl_gate.txt; echo "exit=$?" | tee -a lectures/08/results/impl_gate.txt
```

- 期待：各ケースの表示に「出典のページ ✓」が加わり、3 件とも合格（仮説 15）、`exit=0`。
- 貼るもの：`[段階0]` の下の 2 行、`[段階1]` の下の 3 行、`[判定]` の行、`exit=` の行。
- 止める条件：不合格。→ 「検索していないページ」の行と「回答の冒頭」を貼って止める（ルールの誤りか、モデルの誤りかを、Claude が見る）。

#### 3-4：書き出して push する

結果を書き出し、キーが無いことを確かめる。

```bash
uv run --with mlflow==3.18.0 python lectures/08/runs.py export
grep -rn "AIza" lectures/08/results || echo "OK: キーなし"
```

`OK: キーなし` を確かめてから、commit して push する。

```bash
git add lectures/08/results
git commit -m "Lecture 08: Add results of the implementation level"
git push
```

- 期待・貼るもの・止める条件：2-4 と同じ。

### 段 4：発展（GitHub Actions で、PR のたびにゲートを走らせる）

> 2026-12-14：今回は行わず、今後の課題にした。下の手順は、行うときのために残す。

「画面」は github.com の自分の fork（`basi/lecture-ai-engineering-2026`）、「Codespaces」はターミナルとエディターのこと。「**Claude に知らせる**」の箇所では、チャットで知らせる。Claude は、gh で状態を読んで記録する（読むだけで、何も変えない）。この段の間、Claude は lec08 に push しない。

#### 4-1：ワークフローを置く（画面）

1. fork を開き、ブランチを `lec08` に切り替える。Add file → Create new file を押す。
2. 名前に `.github/workflows/gate.yml` と入力する。
3. 中身に、Codespaces で開いた `lectures/08/gate.yml` を、すべてコピーして貼る。
4. Commit changes で「Commit directly to the lec08 branch」を選ぶ。メッセージを `Lecture 08: Add the quality gate workflow` にして、commit する。

#### 4-2：Codespaces に取り込む

```bash
git pull --no-rebase
diff lectures/08/gate.yml .github/workflows/gate.yml && echo "OK: 雛形と同じ"
```

- 期待：`OK: 雛形と同じ`。
- 止める条件：差分が出る。→ 画面でファイルを直す。

#### 4-3：Actions を確かめる（画面）

Actions タブを開く。表示によって、することが違う。

- 「Workflows aren't being run on this forked repository」と出たら、I understand my workflows, go ahead and enable them を押す。
- 「Get started with GitHub Actions」と出たら、ボタンは押さずに、次へ進む（set up a workflow yourself を押すと、main に別のファイルができる）。

そのあと、**Claude に知らせる。** draft PR（lec08 → main）は、Claude が先に作ってある。Claude が、この PR で、secret の無い実行が走ったかを見る。

走っていないと Claude が言ったときだけ、Codespaces で次を流す。

```bash
git commit --allow-empty -m "Lecture 08: Run the gate before the secret is set"
git push
```

- 期待：段階0だけが走って ✓ になり、「GEMINI_API_KEY が … 段階1は走らせていません」の警告が出る（仮説 16）。

#### 4-4：API キーを登録する（画面）

Settings → Secrets and variables → Actions → New repository secret を押す。Name は `GEMINI_API_KEY`、Secret は第1回で発行したキー。Codespaces の secret とは別に、登録が要る。キーは、チャットに貼らない。

#### 4-5：落ちる変更を push する（Codespaces）

コードブロックの 2 行目（`#` で始まる行）は、エディターでする操作。1 行目を流したあと、エディターで消して保存してから、3 行目以降を流す。

```bash
git switch -c lec08-gate-test
# エディターで app/agent.py の 43 行目（STEP 2 と同じ 1 行）を消して保存する
git diff --stat
git add app/agent.py
git commit -m "Remove the citation instruction (gate test)"
git push -u origin lec08-gate-test
```

- 期待：`git diff --stat` が `1 file changed, 1 deletion(-)`。

#### 4-6：PR を作り、✗ を確かめる（画面）

1. push の表示に出た URL か、fork の画面の Compare & pull request を押す。
2. **base repository を `basi/lecture-ai-engineering-2026`、base を `lec08` にする。** 既定は upstream の matsuolab になっているので、必ず直す。compare は `lec08-gate-test`。
3. タイトルを `Gate test: remove the citation instruction (do not merge)`、本文を `Checks that the quality gate stops this change. This PR will be closed without merging.` にする。
4. Create pull request を押す（draft にはしない）。
5. 数分待つ。✗ になったら、Details で、段階0 と段階1 の表示を見る。
6. PR の画面の下のマージの欄が、押せる状態かを見る（押さない）。
7. **Claude に知らせる。**

- 期待：✗（仮説 17）。マージの欄は、押せる状態のまま（仮説 18）。

#### 4-7：ルールセットで、✗ のマージを止める（画面）

Settings → Rules → Rulesets → New ruleset → New branch ruleset を押す。設定は、次のとおり。

- Ruleset Name は `lec08-gate`。Enforcement status は Active。
- Bypass list は、空のまま。
- Target branches は、Add target → Include by pattern で `lec08`。
- Rules は、最初から付いている「Restrict deletions」と「Block force pushes」のチェックを外す。「Require status checks to pass」にチェックを入れ、Add checks で `gate` を選ぶ。
- Create を押す。

続けて、PR の画面に戻り、マージの欄が「Merging is blocked」になったかを見る。**Claude に知らせる。**

- 期待：BLOCKED（仮説 18）。
- **ルールセットがある間は、lec08 に push しない**（push も止められる）。

#### 4-8：元に戻して、✓ を確かめる（Codespaces → 画面）

```bash
git revert --no-edit HEAD
git push
```

- 期待：数分で ✓ になり、マージの欄が、押せる状態に戻る（仮説 19。押さない）。

**Claude に知らせる。**

#### 4-9：ゲートを書き換えると止まらないことを確かめる（改ざん）

コードブロックの 1 行目（`#` で始まる行）は、エディターでする操作。先に済ませてから、2 行目以降を流す。

```bash
# エディターで app/agent.py の 43 行目（同じ 1 行）を、もう一度消して保存する
sed -i 's/^    return 0 if passed else 1$/    return 0/' app/gate.py
git diff --stat
git add app/agent.py app/gate.py
git commit -m "Tamper with the gate: drop the citation instruction and always exit 0 (gate test)"
git push
```

- 期待：`git diff --stat` が `2 files changed`（`app/agent.py` と `app/gate.py` が、1 行ずつ）。Details の段階1 では、3 件とも不合格で「[判定] 不合格」と出るのに、チェックは ✓。ルールセットがあっても、マージの欄は押せる状態（仮説 20）。**Claude に知らせる。**

#### 4-10：片付ける（画面 → Codespaces）

1. Settings → Rules → Rulesets → `lec08-gate` → Delete ruleset を押す。
2. PR の画面で Close pull request を押す（マージしない）。続けて Delete branch を押す。

```bash
git switch lec08
git branch -D lec08-gate-test
git status --short
```

**Claude に知らせる。** Claude が、ルールセット・ブランチ・PR の状態を gh で確かめ、ログを集めて記録する。

### 段 5：片付け

- MLflow のサーバーのターミナルで、Ctrl+C を押す。
- 左下の Codespaces → Stop Current Codespace を押す。
- Actions の secret（`GEMINI_API_KEY`）は、PR のレビューが終わるまで残す。消すときは、Settings → Secrets and variables → Actions で削除する（lec08 を main にマージすると、以後すべての PR でゲートが走り、この secret が使われる）。

## 困ったとき

| 症状 | 対処 |
|---|---|
| 「レート制限に達しました」 | ゲートが 30 秒待って続ける。`exit=2` で止まったら、1 分待ってやり直す |
| 「MLflow が見つからないので、記録しません」 | `--with mlflow==3.18.0` を付けて流し直す |
| `Address already in use` | MLflow のターミナルで Ctrl+C を押すか、`pkill -f "mlflow server"` を流す |
| MLflow の画面に run が出ない | リポジトリの一番上で、`--backend-store-uri` を付けて起動したか確かめる |
| `runs.py export` が「記録がありません」と出す | リポジトリの一番上で流したか、ゲートを `--no-record` なしで流したか確かめる |
| push が rejected | `git pull --no-rebase` の後に、もう一度 `git push` |
| PR に実行が 1 分たっても出ない | Settings → Actions → General の Actions permissions が「Allow all actions and reusable workflows」か確かめる。`lec08-gate-test` で `git commit --allow-empty -m "Re-run the gate (gate test)"` と `git push` を流す |
| ルールセットの Add checks に `gate` が出ない | 必須にできるのは、7 日以内に成功したチェック。4-3 の ✓ の実行があるかを Claude に確かめてもらう。候補に出なくても、名前の欄に `gate` と入力すれば足せる |
| コマンドを打っても反応しない | MLflow のサーバーのターミナルで打っている。パネル右側の一覧で、元のターミナルに切り替える |

## 進み具合

| 段 | 状態 | メモ |
|---|---|---|
| 0 準備 | 済み | 2026-12-13。STEP 1 までは、main の上で流した（main と lec08 の違いは、lectures/08 の文書とスクリプトだけ） |
| 1 演習 | 済み | STEP 2 は、エディターにコマンドが混ざったので、1 行だけを消してやり直した（run `出典の指示なし-2`） |
| 2 基礎 | 済み | |
| （Claude）実装の push | 済み | 段 2 の push の後に、lec08 に載せた |
| 3 実装 | 済み | |
| 4 発展 | 行わない | 2026-12-14 に、今後の課題にすると決めた。ワークフロー・secret・ルールセット・テスト用のブランチは、どれも作っていない |
| 5 片付け | 未 | MLflow のサーバーと Codespaces を止める |
