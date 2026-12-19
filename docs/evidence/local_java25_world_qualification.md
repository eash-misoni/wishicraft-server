# 修正版 Java / 使い捨て world 参加確認（進行中）

## 分離と目的

main `091b1c3b5e35c92f491ff0478cbeefd0c3d25196` からの独立 slice。
PR #29（open/draft、`7aa20ac7dac3be9b985d9923d773acb53bf75e90`）へ混ぜない。
START-001/003/005 の実観測と正常保存のローカル確認が目的。
12月16日の自動停止調査、既存 world、本番設定/イメージ固定値、署名・発行経路は変更しない。

## 確認できたこと

- 候補 image:
  `ghcr.io/itzg/minecraft-server:2026.11.1-java25@sha256:d730a1978d4a0e5ae5852784a29e4692864a051a47ba9ef8e43228c9bbafb3e2`。
- 指定 platform の pull 成功。image inspect は `amd64 linux`、image ID は
  `sha256:6df439c2a1c910e6df957a04dfb905d4ec3de8b37ee1b5d7e297b0054f11ef94`。
- `--network none --entrypoint /bin/sh` の通常版確認で、実行した JVM は
  `Temurin-25.0.5.1+2-LTS` / `openjdk 25.0.5.1`、`uname -m` は `x86_64`。
  これは image 内 JVM の確認であり、まだ Minecraft server process の確認ではない。
- MCProtocolLib `feature/26.2` の commit
  `029f4376f432a5977597fda7d71bc6a9589a130b` を取得し、codec の version `26.2` /
  protocol `776` をソースで照合した。tagged release ではなく固定 source commit の候補。
- ビルド/クライアント用の user-local Temurin `21.0.13.1+2-LTS` も公式 SHA-256 で確認。
  archive SHA-256: `bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e`。
  ホスト既設 JVM や本番用 JVM は更新していない。

## 通信許可のブロッカー

公式 MCProtocolLib 配布先 `repo.opencollab.dev` が proxy 403（許可先外）。
正規の環境変更で同 host と Mojang の `piston-data.mojang.com` /
`piston-meta.mojang.com` / `libraries.minecraft.net` の取得許可を申請した。
親 Dot の設定保存確認待ちのため、この取得を再試行しない。
Gradle 自体の proxy/CA 差は既存 proxy と Java truststore 設定で対処し、TLS 検証は維持する。

## 実参加で必要な証拠と次の手順

1. 公式の固定 Vanilla 26.2 jar と MCProtocolLib 依存物を正規取得し、hash/source revision を記録。
2. 新しい専用 root だけに、通常経路から切り離した使い捨てセーブA/Bを事前作成する。
   fixture の world 識別情報をゲーム内 block entity に保存し、期待値は起動前に固定する。
   看板等はテスト補助で、本番に必須とする仕様ではない。
3. loopback または公開 port なしの同一 container network namespace だけで Vanilla 26.2 を起動。
   実 server の JVM executable/version と server version を別途取得する。
4. ローカル模擬アカウントを使う実 protocol client で login/configuration/game state、position
   acknowledgement、ゲーム内 block entity NBT の読み取りを行う。fixture の debug query 権限は
   使い捨て world 内だけの明示 OP とし、実アカウントや通常認証の迂回には使用しない。
5. 同じ session の client entity ID / player と、今回の server process の join record を照合する。
   正常保存・停止後、同じセーブを使う別 process で再参加し、永続した識別情報を再読する。
6. 同じローカル接続先で事前作成済みBへ切り替え、client の実参加と別識別情報を確認してから
   wrong-world 拒否を実施済みとする。ready=false、対象 world 参加時間=null を要求する。

`tests/local_world_join_evidence.py` はこの照合の test-only gate。
unit test の成功は実参加・保存・再起動や wrong-world 実試験の成功ではない。
実 Minecraft login、ゲーム内読み取り、保存/別 process 再起動、wrong-world 実試験は
現時点ですべて **未実施**。container entrypoint / 既存 Compose の互換性も未確認。
実データ、AWS/Discord、公開 port、DNS/IAM、費用、deploy は対象外。

## 公式参照

- [itzg 2026.11.1](https://github.com/itzg/docker-minecraft-server/releases/tag/2026.11.1)
- [Temurin CSPU の修正版](https://adoptium.net/news/2026/11/eclipse-temurin-8u514-110331-170211-210131-25051-27011-available)
- [MCProtocolLib 26.2 固定 source](https://github.com/GeyserMC/MCProtocolLib/tree/029f4376f432a5977597fda7d71bc6a9589a130b)
