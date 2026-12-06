# 第7回 演習の記録

Codespaces で表示した出力を、ユーザーから受け取ったまま残す。アカウント ID は `<ACCOUNT_ID>` に、メールアドレスは `<EMAIL>` に伏せてある（problem.md の STEP 3 の手順 5 の `sed`）。

## STEP 3：変更計画（`terraform show -no-color day7.tfplan | sed …`）

### 最後の行

```text
Plan: 36 to add, 0 to change, 0 to destroy.
```

### 作られるリソース（36 件）と、apply のときに読まれる data（1 件）

```text
  # data.aws_iam_policy_document.website_bucket will be read during apply
  # aws_api_gateway_authorizer.cognito will be created
  # aws_api_gateway_deployment.chatbot will be created
  # aws_api_gateway_gateway_response.cors["DEFAULT_4XX"] will be created
  # aws_api_gateway_gateway_response.cors["DEFAULT_5XX"] will be created
  # aws_api_gateway_integration.chat_post will be created
  # aws_api_gateway_integration.options["chat"] will be created
  # aws_api_gateway_integration.options["root"] will be created
  # aws_api_gateway_integration_response.options["chat"] will be created
  # aws_api_gateway_integration_response.options["root"] will be created
  # aws_api_gateway_method.chat_post will be created
  # aws_api_gateway_method.options["chat"] will be created
  # aws_api_gateway_method.options["root"] will be created
  # aws_api_gateway_method_response.options["chat"] will be created
  # aws_api_gateway_method_response.options["root"] will be created
  # aws_api_gateway_resource.chat will be created
  # aws_api_gateway_rest_api.chatbot will be created
  # aws_api_gateway_stage.prod will be created
  # aws_cloudfront_distribution.website will be created
  # aws_cloudfront_origin_access_control.website will be created
  # aws_cloudwatch_log_group.chat_lambda will be created
  # aws_cognito_user.allowed[0] will be created
  # aws_cognito_user_pool.chatbot will be created
  # aws_cognito_user_pool_client.chatbot will be created
  # aws_iam_role.chat_lambda will be created
  # aws_iam_role_policy.chat_lambda_bedrock will be created
  # aws_iam_role_policy_attachment.chat_lambda_basic will be created
  # aws_lambda_function.chat will be created
  # aws_lambda_permission.api_gateway will be created
  # aws_s3_bucket.website will be created
  # aws_s3_bucket_cors_configuration.website will be created
  # aws_s3_bucket_policy.website will be created
  # aws_s3_bucket_public_access_block.website will be created
  # aws_s3_object.config_js will be created
  # aws_s3_object.frontend["assets/index-CcxwEGk7.css"] will be created
  # aws_s3_object.frontend["assets/index-Y9S7VBKr.js"] will be created
  # aws_s3_object.index_html will be created
```

### 公開範囲と権限に関わる設定（plan から抜き出した行）

```text
# aws_api_gateway_authorizer.cognito
      + authorizer_result_ttl_in_seconds = 300
      + identity_source                  = "method.request.header.Authorization"
      + type                             = "COGNITO_USER_POOLS"
# aws_api_gateway_method.chat_post
      + authorization    = "COGNITO_USER_POOLS"
# aws_api_gateway_method.options["chat"] と ["root"]
      + authorization    = "NONE"
# aws_api_gateway_integration.chat_post
      + timeout_milliseconds    = 29000
      + type                    = "AWS_PROXY"
# aws_cognito_user_pool.chatbot
          + allow_admin_create_user_only = true
      + mfa_configuration          = "OFF"
          + minimum_length                   = 8
# aws_cognito_user_pool_client.chatbot
      + explicit_auth_flows                           = [
          + "ALLOW_REFRESH_TOKEN_AUTH",
          + "ALLOW_USER_SRP_AUTH",
        ]
      + generate_secret                               = false
# aws_s3_bucket_public_access_block.website
      + block_public_acls       = true
      + block_public_policy     = true
      + ignore_public_acls      = true
      + restrict_public_buckets = true
# data.aws_iam_policy_document.website_bucket（バケットポリシー）
          + actions   = [
              + "s3:GetObject",
            ]
          + sid       = "AllowCloudFrontServicePrincipalReadOnly"
              + variable = "AWS:SourceArn"
              + identifiers = [
                  + "cloudfront.amazonaws.com",
                ]
# aws_cloudfront_distribution.website
      + price_class                     = "PriceClass_All"
          + viewer_protocol_policy     = "redirect-to-https"
          + cloudfront_default_certificate = true
          + minimum_protocol_version       = "TLSv1"
# aws_cloudwatch_log_group.chat_lambda
      + retention_in_days           = 7
```

### `aws_iam_role_policy.chat_lambda_bedrock`

```text
  # aws_iam_role_policy.chat_lambda_bedrock will be created
  + resource "aws_iam_role_policy" "chat_lambda_bedrock" {
      + id          = (known after apply)
      + name        = "bedrock-invoke"
      + name_prefix = (known after apply)
      + policy      = jsonencode(
            {
              + Statement = [
                  + {
                      + Action   = [
                          + "bedrock:InvokeModelWithResponseStream",
                          + "bedrock:InvokeModel",
                        ]
                      + Effect   = "Allow"
                      + Resource = "*"
                    },
                  + {
                      + Action   = "sts:AssumeRole"
                      + Effect   = "Allow"
                      + Resource = "arn:aws:iam::<ACCOUNT_ID>:role/simplechat-shared-bedrock"
                    },
                ]
              + Version   = "2012-10-17"
            }
        )
      + role        = (known after apply)
    }
```

### `aws_lambda_function.chat`

answer.md の演習の欄に、そのまま貼った（36 行）。

## STEP 4：apply の結果

`Apply complete!` の行は、画面に残っていなかった。代わりに数えた、state のリソース（data を除く）の件数：

```text
$ terraform state list | grep -vc '^data\.'
36
```

## STEP 4：`terraform output -raw cloudfront_distribution_id`

```text
E3VTPCQFEBGW2M
```

## STEP 5：共有の Bedrock に切り替わったか

`aws logs tail /aws/lambda/simplechat-chat --since 12h --filter-pattern '?Switching ?"cannot use Bedrock"'` は、何も表示しなかった（2026-12-07）。自分のアカウントの Bedrock で答えている。

## STEP 5：ログイン前の API（`curl -si … | head -1`）

```text
HTTP/2 401
```

## STEP 5：Lambda のログ（problem.md の STEP 5 の手順 7 のコマンド）

```text
2026-12-06T15:37:00.387000+00:00 2026/12/06/[$LATEST]d9c6aeca96d345d3ad0587a53cd9dc15 Using model: us.amazon.nova-lite-v1:0
2026-12-06T15:37:03.232000+00:00 2026/12/06/[$LATEST]d9c6aeca96d345d3ad0587a53cd9dc15 Bedrock response: {"output": {"message": {"content": [{"text": "こんにちは！「LLM 講座」について詳しく説明しますね。\n\nLLM とは「Master of Laws」のことで、法学の修士号を指します。この講座は、法律の分野でさらなる専門知識を深めたい人向けのプログラムです。以下に、LLM 講座の一般的な特徴や内容をいくつか紹介します。\n\n### 特徴\n\n1. **専門分野の選択**：\n   LLM 講座では、多くの場合、特定の法律分野を選択することができます。例えば、国際法、知的財産法、ビジネス法、環境法など、様々な選択肢があります。\n\n2. **学習形態**：\n   - **フルタイム**：通常1〜2年で修了する集中的なコース。\n   - **パートタイム**：仕事や他の責任を抱えながら学ぶための夜間や週末のコース。\n\n3. **英語圏での提供**：\n   多くの LLM 講座は英語で提供され、特に米国や英国、オーストラリアなどの英語圏の大学で人気があります。\n\n### カリキュラム\n\nLLM 講座のカリキュラムは、選択した専門分野に応じて異なりますが、一般的には以下のような内容が含まれます。\n\n1. **コア科目**：\n   - 法理論\n   - 憲法\n   - 民法\n   - 刑法\n\n2. **選択科目**：\n   - 国際商事法\n   - 人権法\n   - デジタルプライバシー法\n   - 環境法\n\n3. **実務経験**：\n   - 法廷実習\n   - クリニック\n   - インターンシップ\n\n### 受講資格\n\n- **学士号**：多くの LLM プログラムでは、法学の学士号（LL.B.）または同等の資格が必要です。\n- **英語能力**：英語で学ぶプログラムでは、TOEFL や IELTS などの英語能力試験スコアが必要になる場合があります。\n\n### キャリアへの影響\n\nLLM 修了後、多くの卒業生は、法律事務所、企業法務部門、政府機関、非政府組織（NGO）などで法律専門家として働きます。また、更に高い専門性を目指して、法曹養成機関や研究機関でのキャ"}], "role": "assistant"}}, "stopReason": "max_tokens", "usage": {"inputTokens": 6, "outputTokens": 512, "totalTokens": 518, "cacheReadInputTokenCount": 0, "cacheWriteInputTokenCount": 0}}
2026-12-06T15:37:03.248000+00:00 2026/12/06/[$LATEST]d9c6aeca96d345d3ad0587a53cd9dc15 REPORT RequestId: 57160b4e-1778-40f1-98aa-b97636998725       Duration: 4583.77 ms       Billed Duration: 4917 ms        Memory Size: 128 MB     Max Memory Used: 90 MB     Init Duration: 332.79 ms
```
