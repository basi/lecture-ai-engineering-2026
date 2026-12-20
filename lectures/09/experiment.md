# 第9回 宿題の実験手順（GitHub Codespaces・open-quri）

演習（STEP 1〜3）と、宿題の基礎・実装・発展を、open-quri の fork の Codespace で 1 段ずつ流す手順書。**この手順書の「貼るもの」は、すべて「Claude Code のチャットに貼る」ものを指す。**

- 今回の Codespace は open-quri の fork なので、この講座リポジトリへは push しない。
- 結果は、`runs.py export` が書き出すファイルをエディターで開いて全部コピーし、チャットに貼る。Claude が `lectures/09/results/` に書き写して commit する。
- 仮説と判定の基準は、流す前に [answer.md](answer.md) に記録した。
- コードブロックは Codespace（Linux）で流す。手元の Mac では流さない。

## 使うファイル

| もの | 場所 | 説明 |
|---|---|---|
| open-quri（A） | `/workspaces/open-quri` | `pnpm dev` で動かす（demo-api は 8001 番）。演習の STEP 3 のほかは変えない |
| open-quri（B） | `/workspaces/open-quri-b` | 段 3・4 で `git worktree` で作る。パッチを 1 つだけ当てて、8002 番で動かす |
| 講座リポジトリ（読むだけ） | `/workspaces/aie-lec09` | `lec09` ブランチの clone。下の 3 つを使う |
| 送る・書き出すスクリプト | `lectures/09/runs.py` | `check`・`ask`・`export`・`summary` |
| 質問 | `lectures/09/questions.jsonl` | q00（STEP 1）と q01〜q24（評価用） |
| パッチ | `lectures/09/patches/` | `step3.patch`（STEP 3）、`impl.patch`（実装。段 2 の後に Claude が足す）、`topk3.patch`（発展） |
| 記録 | `/workspaces/lec09-out/` | `runs.jsonl`（送った記録）、`snap/`（トレースの写し。教材の本文は除く）、`<ラベル>_part<i>of<n>.txt`（貼るファイル） |
| トレース | `apps/demo-api/data/traces.jsonl` | A と B で別のファイル。runs.py が thread_id で引く |

## 伏せること・外へ送られるもの

- インデックス（`index.sqlite`）とトレースには、受講生にしか配られていない教材の本文が入っている。
  - runs.py の出力には、教材の本文（トレースの `excerpt`）を入れない。
  - ターミナルの `--- trace ---` の `[tool return]` の行には、本文の抜き出しがある。この行は貼らない。貼るのは、手順で指定した行だけ。
  - open-quri の fork（公開）では、commit も push もしない。
  - zip は展開したら消す（`apps/demo-api/*.zip` は `.gitignore` の対象外）。
- API キーは、チャットにも画面のスクリーンショットにも出さない。
  - `check` は、キーの有無だけを出す。
  - `export` は、`AIza` を見つけると、何も書かずに止まる。

### 外へ送られるもの

| 送り先 | 送るもの |
|---|---|
| Gemini API | 質問、システムプロンプト、検索で返った教材の本文（第1〜8回と講座共通の資料の一部） |
| Claude Code のチャット | 貼るファイル（回答の全文、検索語、block_id の先頭 8 字、秒数・トークン数）、`check`・`summary` の出力 |
| GitHub（講座リポジトリの fork、公開） | Claude が commit する `results/`（回答の全文、資料名とページ。教材の本文は含まない） |

## 毎回の準備（ターミナルを開くたび）

```bash
cd /workspaces/open-quri
R=/workspaces/aie-lec09/lectures/09
```

`R` は、ターミナルを開き直すと消える。ターミナルは 3 つ使う。

| ターミナル | 使い方 |
|---|---|
| 1 | `pnpm dev`（A と画面）。止めずに置いておく |
| 2 | `runs.py` と git のコマンド |
| 3 | 段 3・4 の B（`uvicorn`）。止めずに置いておく |

## 進め方の全体

| 段 | すること | 期待 | 時間の目安 | 質問の数 |
|---|---|---|---|---|
| 0 準備 | fork・secret・Codespace・`.env`・インデックス・clone・`check` | `check` に NG が無い | 20 分 | 0 |
| 1 演習 | STEP 1（画面）、STEP 2・3（`ask`） | `prompt=` が `e8bc154203bc` → `657aa0594389` | 20 分 | 5 |
| 2 基礎 | q04〜q24 を A に送る | 21 問とも ok | 15 分 | 21 |
| （Claude） | 判定・分類・仮説を書き、`impl.patch` を push する | — | — | 0 |
| 3 実装 | B に `impl.patch` を当て、2 問 × 3 回を A と B に交互に送る | 12 回とも ok | 20 分 | 12 |
| 4 発展 | B を `topk3.patch` に替え、24 問を A と B に交互に送る | 48 回とも ok。B の検索は 3 件以下 | 35 分 | 48 |
| 5 片付け | 止める・消す | — | 5 分 | 0 |

- 1 問で、回答のモデルを 3〜5 回ほど呼ぶ。合計の約 86 問で、約 260〜430 回になる。
- 無料枠の 1 日の上限（RPD 500）は、日本時間 17 時に戻る。**段 0〜2 と段 3〜4 は、日を分ける。**
- 段 3 は、Claude が段 2 の結果から `impl.patch` を作った後に流す。
- `ask` は、30 秒に 1 問のペースで送る（講義の目安の、1 分に 2 問）。

### どの段でも守ること

- **`ask` が流れている間は、open-quri の `.py` を保存しない。**A は、保存すると起動し直す。流れている質問が切れる。
- **open-quri の fork では、commit も push もしない。**
- パッチは、open-quri のルート（B は `/workspaces/open-quri-b`）で当てる。当てる前に `--check` を流す。エディターでは編集しない。
- 期待と違っても、出力は消さない。やり直すときは、ラベルを変える（例：`base-2`）。
- `ask` が止まったときは、終了コードで分ける。
  - 2（続けて失敗した）：時間をおいて、同じコマンドに `--resume` を付けて流す。1 日の上限なら、日本時間 17 時以降。
  - 3（モデル・プロンプト・件数が期待と違う）：出力を貼って止める。
- 貼るファイルは、エディターで開き、全部を選んでコピーする（Cmd+A → Cmd+C）。ファイルが複数あるときは、1 つずつ貼る。

## 段ごとの手順

### 段 0：準備

#### 0-1：open-quri を fork する（画面）

1. [matsuolab/open-quri](https://github.com/matsuolab/open-quri) を開く。
2. 右上の **Fork** を押し、自分のアカウントに fork する（`basi/open-quri` ができる）。

#### 0-2：キーを fork に使えるようにする（画面）

1. [Settings → Codespaces](https://github.com/settings/codespaces) の「Secrets」で、`GEMINI_API_KEY` の編集を開く。
2. 「Repository access」に `basi/open-quri` を足して保存する。

`ANSWER_AGENT_MODEL_NAME` と `OPENAI_API_KEY` は、secret に登録しない。secret は `.env` より優先されるので、Gemini の設定が上書きされる。

#### 0-3：Codespace を作る（画面）

1. `basi/open-quri` のページで、**Code → Codespaces → Create codespace on main** を押す。
2. 推奨の secret（`OPENAI_API_KEY`・`ANSWER_AGENT_MODEL_NAME`）の入力欄が出たら、空のまま進む。
3. 依存のインストールが終わり、ターミナルにプロンプトが戻るまで待つ（数分）。

#### 0-4：`.env` を書く

```bash
cd /workspaces/open-quri
printf 'LLM_PROVIDER=gemini\nANSWER_AGENT_MODEL_NAME=gemini-3.5-flash-lite\n' > apps/demo-api/.env
cat apps/demo-api/.env
```

- 期待：2 行が出る。

#### 0-5：インデックスを置く

1. Finder から `notebooks/aie-index-gemini.zip` を、左のエクスプローラーの `apps/demo-api/` にドラッグする。手元の 3 つの zip は同じ中身なので、どれでもよい。
2. 次を流す。

```bash
cd /workspaces/open-quri/apps/demo-api && unzip -o aie-index-gemini.zip && rm aie-index-gemini.zip && cd /workspaces/open-quri
ls -l apps/demo-api/data/index.sqlite
git status --short
```

- 期待：`index.sqlite` が 43077632 バイト。`git status` は何も出ない。

#### 0-6：講座リポジトリを clone する（Claude の push の後）

```bash
git clone --depth 1 -b lec09 https://github.com/basi/lecture-ai-engineering-2026.git /workspaces/aie-lec09
```

- 公開リポジトリなので、読むだけならキーは要らない。

#### 0-7：環境を確かめる

```bash
cd /workspaces/open-quri
R=/workspaces/aie-lec09/lectures/09
python3 $R/runs.py check
```

- 期待
  - HEAD が `88206147a73e`。fork の main を upstream に合わせて `git pull` した場合は `a5110e8cfdb5` でもよい（2026-12-20 の更新は画面だけで、回答を作る側は同じ。`check` は OK と出す）。
  - `pydantic_ai_engine.py` と `main.py` の指紋が「変更前」。
  - 計算したプロンプトが `e8bc154203bc`（変更前）。
  - インデックスの sha256 が一致する。
  - `GEMINI_API_KEY` が `set`。`LLM_PROVIDER` と `ANSWER_AGENT_MODEL_NAME` は環境変数に無い。
  - health は、起動前なので `--` でよい。
- 貼るもの：出力の全部。
- 止める条件：`NG` がある。→ 貼って止める。

### 段 1：演習（STEP 1〜3）

手順は [problem.md](problem.md) の STEP 1〜3 と同じ。STEP 2・3 は、画面の代わりに `runs.py ask` で送る（画面と同じ API で、毎回新しいスレッドになる）。

#### 1-1：STEP 1 起動して、画面から 1 問送る

ターミナル 1：

```bash
cd /workspaces/open-quri
pnpm dev
```

- 期待：「demo-api (http://localhost:8001, LLM_PROVIDER=gemini) と learning-app を起動します...」と出る。「モックモード」とは出ない。

1. 「ポート」タブから 5173 番を開く（自動で開くこともある）。
2. 画面で、次の質問（q00）を送る。

```text
講義は毎週何曜日の何時から？
```

3. 回答が返ったら、ターミナル 1 の `--- trace ---` から `--- end trace ---` までを読む。

- 貼るもの：起動の 1 行と、トレースの `[answer]` の行と `[versions]` の行。`[tool return]` の行は貼らない。
- 期待：`model=gemini-3.5-flash-lite`、`prompt=e8bc154203bc`。
- 止める条件：`prompt=` が違う。→ 貼って止める。

#### 1-2：STEP 2 3 問を送り、書き出す

ターミナル 2：

```bash
cd /workspaces/open-quri
R=/workspaces/aie-lec09/lectures/09
python3 $R/runs.py ask --label step2 --ids q01-q03 --expect-prompt e8bc154203bc
python3 $R/runs.py export --label step2
code /workspaces/lec09-out/step2_part1of1.txt
```

- 期待：3 問とも `ok`（2 分ほど）。書き出すファイルは 1 つ。
- 貼るもの：開いたファイルの全部。
- **Claude が、貼った文を読み込めたと返すまで待つ**（送る・書き出す・読み込むが通しで動くかを、ここで確かめる）。

#### 1-3：STEP 3 システムプロンプトに 1 文を足して、同じ質問を送る

ターミナル 2：

```bash
cd /workspaces/open-quri
git apply --check $R/patches/step3.patch && git apply $R/patches/step3.patch
git diff --stat
python3 $R/runs.py check | grep -E '指紋|システムプロンプト'
```

- 期待
  - `1 file changed, 1 insertion(+), 1 deletion(-)`
  - 指紋は「STEP 3」、計算したプロンプトは `657aa0594389`
  - ターミナル 1 に「Reloading」と出る。10 秒ほど待つ。

```bash
python3 $R/runs.py ask --label step3 --ids q01 --expect-prompt 657aa0594389
python3 $R/runs.py export --label step3
code /workspaces/lec09-out/step3_part1of1.txt
```

- 貼るもの：開いたファイルの全部。

#### 1-4：元に戻す

```bash
git apply -R $R/patches/step3.patch
git status --short
python3 $R/runs.py check | grep -E '指紋|システムプロンプト'
```

- 期待：`git status` は何も出ない。計算したプロンプトは `e8bc154203bc`（変更前）。ターミナル 1 に「Reloading」と出る。

### 段 2：基礎（q04〜q24）

#### 2-1：送る

```bash
python3 $R/runs.py ask --label base --ids q04-q24 --expect-prompt e8bc154203bc
```

- 期待：21 問とも `ok`（12〜15 分）。
- 止める条件：終了コード 3。→ 貼って止める。終了コード 2 は、時間をおいて `--resume` を付けて流す。

#### 2-2：書き出す

```bash
python3 $R/runs.py export --label base
python3 $R/runs.py summary --label step2,base
```

- 貼るもの
  - `export` が出したファイル（`base_part1of3.txt` など）を 1 つずつ。
  - `summary` の出力。

#### 2-3：今日の分を止める

1. ターミナル 1 で **Ctrl+C** を押す。
2. 画面左下の「Codespaces」→「Stop Current Codespace」で止める。

### （Claude）判定と、実装の準備

Claude が次のことを行い、`lec09` に push して知らせる。

1. 段 1・2 の 24 問を判定し、分類する。
2. 取り組む分類を選び、仮説を answer.md に記録する。
3. `impl.patch` を作り、段 3 のコマンド（比べる 2 問と、期待するプロンプト）を、この手順書に書く。

### 段 3：実装（B に 1 か所の変更、2 問 × 3 回を交互に）

#### 3-0：再開する

1. fork のページから Codespace を開き直す。
2. ターミナル 1 で `pnpm dev` を流す。
3. ターミナル 2 で次を流す。

```bash
cd /workspaces/open-quri
R=/workspaces/aie-lec09/lectures/09
git -C /workspaces/aie-lec09 pull --ff-only
python3 $R/runs.py check
```

- 期待：NG が無い。
- 貼るもの：出力の全部。

#### 3-1：B を作る（1 回だけ）

```bash
cd /workspaces/open-quri
git worktree add --detach /workspaces/open-quri-b HEAD
cd /workspaces/open-quri-b
git apply --check $R/patches/impl.patch && git apply $R/patches/impl.patch
git diff --stat
uv sync --frozen --package quri-demo-api
mkdir -p apps/demo-api/data
ln -s /workspaces/open-quri/apps/demo-api/data/index.sqlite apps/demo-api/data/index.sqlite
cp /workspaces/open-quri/apps/demo-api/.env apps/demo-api/.env
cd /workspaces/open-quri
python3 $R/runs.py check --b
```

- 期待：A は「変更前」のまま。B は、`impl.patch` の分だけ変わっている（期待する値は、Claude が段 2 の後にここへ書く）。
- 貼るもの：`check --b` の出力の全部。

#### 3-2：B を起動する

ターミナル 3：

```bash
cd /workspaces/open-quri-b/apps/demo-api && uv run uvicorn src.main:create_app --factory --host 127.0.0.1 --port 8002
```

- 期待：`Uvicorn running on http://127.0.0.1:8002` と出る。

#### 3-3：交互に送る

ターミナル 2（2 問と、B に期待するプロンプトは、Claude が段 2 の後にここへ書く）：

```bash
python3 $R/runs.py ask --label impl --ids （2 問） --repeat 3 \
  --server A=http://127.0.0.1:8001 --server B=http://127.0.0.1:8002 \
  --expect-prompt A=e8bc154203bc --expect-prompt B=（impl のプロンプト）
python3 $R/runs.py export --label impl
python3 $R/runs.py summary --label impl
```

- 期待：12 回とも `ok`（7 分ほど）。
- 貼るもの：書き出したファイルと `summary` の出力。

#### 3-4：B を止めて、戻す

1. ターミナル 3 で **Ctrl+C** を押す。
2. ターミナル 2 で次を流す。

```bash
git -C /workspaces/open-quri-b apply -R $R/patches/impl.patch
git -C /workspaces/open-quri-b status --short
```

- 期待：`git status` は何も出ない。

### 段 4：発展（B を top_k=3 に替え、24 問を交互に）

#### 4-1：B に topk3.patch を当てる

```bash
cd /workspaces/open-quri-b
git apply --check $R/patches/topk3.patch && git apply $R/patches/topk3.patch
git diff --stat
cd /workspaces/open-quri
python3 $R/runs.py check --b
```

- 期待
  - `1 file changed, 2 insertions(+), 2 deletions(-)`
  - B の `main.py` の指紋は「top_k=3」、計算したプロンプトは `e8bc154203bc`（変更前と同じ）
  - A は「変更前」のまま。
- 貼るもの：`check --b` の出力の全部。

#### 4-2：B を起動し直す

ターミナル 3：

```bash
cd /workspaces/open-quri-b/apps/demo-api && uv run uvicorn src.main:create_app --factory --host 127.0.0.1 --port 8002
```

#### 4-3：交互に送る

ターミナル 2：

```bash
python3 $R/runs.py ask --label adv --ids all \
  --server A=http://127.0.0.1:8001 --server B=http://127.0.0.1:8002 \
  --expect-prompt e8bc154203bc --max-results B=3
```

- 期待：48 回とも `ok`（25〜30 分）。B の検索は、どれも 3 件以下。
- 止める条件：終了コード 3（B が 4 件以上を返した＝パッチが効いていない、など）。→ 貼って止める。
- Codespace のタブは、閉じずに開いておく。止まったときは、開き直して `pnpm dev` と B を起動し、同じコマンドに `--resume` を付けて流す。

#### 4-4：書き出す

```bash
python3 $R/runs.py export --label adv
python3 $R/runs.py summary --label adv
```

- 貼るもの：書き出したファイル（6 つ前後）を 1 つずつと、`summary` の出力。

### 段 5：片付け

1. ターミナル 1 と 3 で **Ctrl+C** を押す。
2. Codespace を止める（「Codespaces」→「Stop Current Codespace」）。
3. Claude が answer.md を書き終え、取り直しが要らないと分かったら、Codespace を削除する。インデックス（受講生限定の資料）が入っているため。
4. 必要なら、`GEMINI_API_KEY` の Repository access から `basi/open-quri` を外す。

## 困ったとき

| 症状 | 対処 |
|---|---|
| `check` で HEAD が NG | `88206147a73e` とも `a5110e8cfdb5` とも違う。upstream がさらに更新されている。`git log --oneline -3` を貼って止める（Claude が、回答を作る側が変わったかを確かめ、必要ならパッチと期待の値を作り直す） |
| `check` で `LLM_PROVIDER` か `ANSWER_AGENT_MODEL_NAME` が環境変数にある | secret か `export` が `.env` を上書きしている。secret なら Repository access から fork を外し、Codespace を止めて開き直す |
| 「モックモード」で起動した | `check` を流して貼る。`GEMINI_API_KEY` が `missing` なら、0-2 を確かめて Codespace を止めて開き直す |
| 「埋め込みモデルが一致しない」と出る | zip が違う。`aie-index-gemini.zip` を使う |
| `ask` が「サーバーに繋がりません」で止まる | A はターミナル 1 の `pnpm dev`、B はターミナル 3 の `uvicorn` が動いているかを見る |
| `ask` が 429・503 で何度も待つ | そのまま待つ。続けて失敗すると終了コード 2 で止まるので、時間をおいて `--resume` を付けて流す |
| `ask` が終了コード 3 で止まる | 出力を貼って止める |
| B が起動しない | ターミナル 3 の最後の 20 行を貼って止める |
| Codespace が止まっていた | 開き直し、`R=…` を流し、`pnpm dev`（段 3・4 は B も）を起動して、同じコマンドに `--resume` を付けて流す |

## 進み具合

| 段 | 状態 |
|---|---|
| 0 準備 | 済み（2026-12-18。`check` に NG なし） |
| 1 演習 | STEP 1・2 は済み（2026-12-18〜21。STEP 2 は 503 で 14 回やり直した）。STEP 3 は未 |
| 2 基礎 | q04〜q12 は済み（2026-12-21）。基礎は 12 問で完了とした。q13〜q24 は未 |
| （Claude）判定と実装の準備 | 12 問の判定・分類と answer.md は済み。`impl.patch` は未 |
| 3 実装 | 未 |
| 4 発展 | 未 |
| 5 片付け | 未 |
