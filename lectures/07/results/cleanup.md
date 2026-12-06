# 第7回 片付けの記録

2026-12-07、宿題の記録を書き終えてから、Codespaces で片付けた。出力はユーザーから受け取ったもので、アカウント ID は伏せてある（伏せる前の行は残さない）。

## C-2：`terraform destroy`（最後の行）

```text
Destroy complete! Resources: 37 destroyed.
```

- 37 件は、演習の 36 件と、発展2 のエイリアス 1 件。

## C-3：state 用のバケットの削除（`delete-state-bucket.sh` の最後の 3 行を `mask.sh` に通したもの）

```text
Versions: 51 件を削除しました。
DeleteMarkers: 33 件を削除しました。
バケット simplechat-tfstate-<ACCOUNT_ID>-us-east-1 を削除しました
```

- バケットには、state の版が 51 件と、削除マーカーが 33 件残っていた。バージョニングで、apply のたびに state の前の版が残るため。

## C-4：シークレットの削除

```text
$ aws secretsmanager delete-secret --secret-id simplechat/gemini-api-key --force-delete-without-recovery --query Name --output text 2>&1 | mask.sh
simplechat/gemini-api-key
```

## C-5：作業ツリーを元に戻す

`git restore simplechat` と、`lambda_alias.tf`・`canary.auto.tfvars` の削除のあと、`git status --short` は何も表示しなかった。

## C-6：残っていないことの確認（CLI）

```text
aws: [ERROR]: An error occurred (ResourceNotFoundException) when calling the GetFunction operation: Function not found: arn:aws:lambda:us-east-1:<ACCOUNT_ID>:function:simplechat-chat
API Gateway:（なし）
Cognito:（なし）
CloudFront:（なし）
S3:（なし）
```

- CloudWatch Logs と Secrets Manager の確認は、貼り付けたコマンドの行が崩れて、最初は流れなかった。1 行ずつ流し直すと、どちらも何も表示しなかった（ロググループ `/aws/lambda/simplechat…` も、シークレット `simplechat/gemini-api-key` も残っていない）。
