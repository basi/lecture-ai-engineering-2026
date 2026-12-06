#!/usr/bin/env bash
# 標準入力の、アカウント ID・メールアドレス・API キー・トークン・公開 URL の ID を伏せて、標準出力に出す
#
# 使い方: terraform show -no-color day7.tfplan | lectures/07/mask.sh
# lectures/07/ask.py の mask() と同じ置き換え（順番も同じ）。どちらかを直したら、もう一方も直す。
# LC_ALL=C: 日本語や、字の途中で切れたバイトが混ざっても、sed が止まらないようにする。
# 12 桁の数字は最後に置き換える（長い数字の一部も伏せる。安全側）。
export LC_ALL=C
exec sed -E \
  -e 's/eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/<JWT>/g' \
  -e 's/AIza[0-9A-Za-z_-]{20,}/<API_KEY>/g' \
  -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+/<EMAIL>/g' \
  -e 's/[a-z0-9]{10}\.execute-api/<API_ID>.execute-api/g' \
  -e 's/[a-z0-9]{12,16}\.cloudfront\.net/<CF_DOMAIN>.cloudfront.net/g' \
  -e 's/[0-9]{12}/<ACCOUNT_ID>/g'
