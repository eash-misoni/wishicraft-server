# 修正版 Java / 使い捨て world 参加確認

標準 entrypoint / Compose の追加検証は [別の検証記録](local_java25_compose_qualification.md) を参照。

## 結果（2026-12-20 UTC）

固定 Vanilla 26.2 と候補 image 内の実 Minecraft JVM を使用し、以下を別々に確認した。
[実測 JSON](local_java25_world_qualification_20261220/observations.json) と
[server/client ログ抜粋](local_java25_world_qualification_20261220/transcript.md) を参照。

| 層 | 実測結果 |
|---|---|
| JOIN | A の事前作成識別を client が読み、今回の server log の player / entity ID と一致 |
| 保存・再起動 | 別の進捗 block を初期読取→client から変更→読戻し→正常保存・停止。別 JVM / 別接続で A の識別と変更後の進捗が両方残存 |
| 別 world | 同じ network namespace / `127.0.0.1:25565` で B へ実参加し別識別を読取。test-only gate は対象 A の ready=false / 参加時間=null |
| container 内 Java | network none の版確認で Temurin 25.0.5.1+2-LTS / x86_64 |
| 実 Minecraft JVM | 稼働中 PID 1 の executable / cmdline / executable hash と、その `/proc/1/exe -version` を取得。26.2 server log / client の実参加を別に照合 |

これはローカル使い捨て offline account に限る検証で、本番 READY、認証、署名、実ホストの合格判定ではない。
START-001/003/005 と正常保存のローカル観測が目的。本番 image 固定値・設定は変更していない。
既存の下書き PR #30 の `d78199b0218cb3adf1b19539ce376a789cc8886d` を取得して継続した。
PR #29 と前チャットの環境には操作していない。

## 新環境の設定反映と通常取得

新インスタンスで source configuration version と latest published configuration version が一致。
`observations_current=true`、network policy は `restricted / enforced`、custom allowlist は
`repo.opencollab.dev`、`piston-meta.mojang.com`、`piston-data.mojang.com`、`libraries.minecraft.net`。
起動完了後と検証終了時の status で確認した。設定名の表示ではなく、この一致と実通信を反映確認の根拠とする。

- 通常の inherited proxy / CA / TLS 検証を維持し、設定変更・代替経路・資格情報切替は行っていない。
- OpenCollab の `maven-releases/org/cloudburstmc/nbt/3.1.0.Final/nbt-3.1.0.Final.pom` は
  **HTTP 404 / Reposilite Resource not found**。前回の宛先拒否 403 とは異なる。単独の404を依存物取得成功とはしない。
- その後、固定 MCProtocolLib source の宣言済み repositories による通常 Gradle 依存解決、
  `:protocol:classes`、`:text-serializer-nbt:jar`、runtime classpath 解決が成功した。
  今回は proxy の宛先拒否を観測していない。
- `piston-meta.mojang.com/mc/game/version_manifest_v2.json` とそこから得た
  `v1/packages/fee09fdb5a5345b3299abdf8c3bf3510ecbb145a/26.2.json` は HTTP 200。
  version metadata の SHA-1 は manifest と一致。
- 固定 server URL は `https://piston-data.mojang.com/v1/objects/823e2250d24b3ddac457a60c92a6a941943fcd6a/server.jar`。
  HTTP 200、60,894,273 bytes、SHA-1 `823e2250d24b3ddac457a60c92a6a941943fcd6a`、
  SHA-256 `cdacdfb25898de5e4b4b0e5ddcc2722f77067e46605709c2d886c000ebb63ec5` を検証。
- metadata に載る `libraries.minecraft.net/at/yawk/lz4/lz4-java/1.10.1/lz4-java-1.10.1.jar` は
  HTTP 200 / 910,232 bytes、metadata の size / SHA-1 と一致。
  server は公式 bundler に同梱された libraries を展開して起動した。

## 固定した runtime と client

- 候補: `ghcr.io/itzg/minecraft-server:2026.11.1-java25@sha256:d730a1978d4a0e5ae5852784a29e4692864a051a47ba9ef8e43228c9bbafb3e2`。
  今回も linux/amd64 pull 成功。image ID は
  `sha256:6df439c2a1c910e6df957a04dfb905d4ec3de8b37ee1b5d7e297b0054f11ef94`。
- 実 server はこの image の `java -Xms512M -Xmx1536M -jar server.jar nogui` として直接起動。
  測定した3プロセスとも `/proc/1/exe` は `/opt/java/openjdk/bin/java`、
  executable SHA-256 は `351ef0d22edde660c5b278e5bb9f2a3c774b51e37e7cba68f6527e04128c1c96`。
  `/proc/1/exe -version` は `Temurin-25.0.5.1+2-LTS`、server log は `26.2`。
  container 内で単に `java -version` を実行した確認と、稼働中 Minecraft プロセスの識別を分けた。
- 実 protocol client: MCProtocolLib `feature/26.2` の source commit
  `029f4376f432a5977597fda7d71bc6a9589a130b`、codec 26.2 / protocol 776。
  library source は変更せずビルドし、local test client をコンパイルした。
- ビルド専用 user-local Temurin `21.0.13.1+2-LTS` は公式 SHA-256
  `bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e` と一致。
  client の実行は server と同じ image 内の Java 25。ホスト既設 Java を更新していない。
- GUI client ではなく実 TCP protocol client による login/configuration/game-state / position ACK / NBT query。
  client は test-only OP / whitelist に明示した模擬アカウント。server は隔離 network 内だけで offline mode。

## 事前作成と測定手順

成功結果は新しい専用 root `/workspace/wishicraft-qualification-v2` に保存した。
A/B の別ディレクトリへ、固定期待値を設定してから準備用 server を起動し、marker を設置・読戻し・保存・停止した。
識別は chest `(0,64,0)`、進捗は別 chest `(2,64,0)` の `CustomName`。
比較値は NBT の実文字列表現（引用符を含む）で起動前に固定し、client の値と完全一致で比較する。

- A 識別: `wishicraft-A-bfd67cac-1366-4caf-971c-c166e252c657`
- B 識別: `wishicraft-B-a69b9dc4-aaff-41cb-acc9-edcaa43d8c97`
- 進捗初期値: `progress-before-client`、変更後: `progress-after-client`

測定中の server 側 console command は `save-all flush` と `stop` のみ。
初回 client は NBT transaction 101 で識別、102 で進捗初期値を読み、
ゲーム内 command `data merge block 2 64 0 {CustomName:'"progress-after-client"'}` を送信し、103 で読戻した。
server 側にも `[QualFirst: Modified block data of 2, 64, 0]` が記録された。
再起動時や B の client には変更 command を送らず、marker の設置・進捗変更を再適用していない。

| 測定 | player / entity ID | server 開始→終了 UTC | 読取と照合 |
|---|---|---|---|
| A-first | QualFirst / 1 | 08:05:50.402→08:06:12.253 | A 一致、進捗 before→after、ready=true |
| A-restart | QualRestart / 1 | 08:06:33.635→08:06:55.269 | 同じ A save / 識別、進捗 after、ready=true |
| B-wrong | QualWrong / 1 | 08:07:13.353→08:07:35.086 | B への参加一致、A ready=false、対象 A 参加時間=null |

3回とも今回の server log の player / entity ID と client game-login の ID、position ACK、NBT query transaction を照合。
entity ID は各 JVM で再使用されるため、それだけでは比較せず run ID / 別 container ID と組み合わせる。
A 初回の終了が再起動の開始より前であることを Docker process lifetime でも確認した。
A 初回・再起動は同じ A ディレクトリを使用し、B では別の事前作成済み save に切り替えた。

3プロセスは同じ隔離 namespace `net:[4026532238]` と同じ IPv4 loopback / port を使用。
namespace 保持用 container 自体は `--network none`、各 server の port bindings は空。
B の拒否は **B へのログイン拒否ではなく、実参加後の test-only 対象 A 判定の拒否**。
`assess_local_join` に実 log / client 観測を渡した結果であり、本番側判定を変更したものではない。
時間値は controller が client invocation から全観測終了まで測定した値で、待機・query・初回変更も含む。
本番の join latency や AWS START 時間には読み替えない。

## 障害切分け、停止、検証範囲

- 初回 Gradle は user home 書込不可、次に既設 JRE の proxy 未設定による DNS failure。
  作業 root 内の `GRADLE_USER_HOME` と inherited proxy / 既存 Java truststore を明示した。
  compiler 不整合は user-local JDK 21 に切り替えて解消。TLS 検証は維持した。
- 先行 root `/workspace/wishicraft-qualification-new` の初回参加試行は観測完了せず失敗扱いで保持。
  runtime classpath に未生成の `text-serializer-nbt-0.1.0.jar` があることを確認し、通常の jar task で生成した。
  先行 client stderr は controller が保存できておらず、元の例外原因そのものは断定しない。
  新版では client の nonzero 終了時も stdout/stderr を保存し、新しい A/B で全項目を再検証した。
- 準備用2回と測定3回の server は `save-all flush` 成功、`stop`、全 dimensions 保存、exit 0 を確認し container を削除。
  測定3回とも OOMKilled=false。client も終了。namespace 保持用 container も停止・削除。
  cleanup 後の `docker ps -a` は空、host の 25565 listener なし。使い捨て save と証跡は再確認用に保持した。
- 隔離起動による hostname / 外部公開鍵取得の警告は raw log に残る。本番認証の実証には使用していない。
- 対象照合 unit tests: **12 passed**。Ruff check / format: 成功（435 files）、mypy: 成功（318 source files）。
  legacy Control Plane の dev synth: 成功。全体 pytest: **2458 passed / 294.31秒**。
  最終 HEAD の通常 CI は PR の最新確認結果を参照。
- 学習 Wiki は Codex Cloud かつ `.local/learning-wiki/` 出力先なしのため、AGENTS.md の条件に従い skip。

標準 image entrypoint、既存 Compose、実 GUI client、本番 authentication / signature、AWS/Discord、
既存 world、公開 port、実ホスト、deploy は未検証・対象外。merge や追加 PR は行わず下書き PR #30 を維持する。

## 公式参照

- [itzg 2026.11.1](https://github.com/itzg/docker-minecraft-server/releases/tag/2026.11.1)
- [固定 Temurin 21](https://github.com/adoptium/temurin21-binaries/releases/tag/jdk-21.0.13.1%2B2)
- [MCProtocolLib 固定 source](https://github.com/GeyserMC/MCProtocolLib/tree/029f4376f432a5977597fda7d71bc6a9589a130b)
- [Vanilla 26.2 metadata](https://piston-meta.mojang.com/v1/packages/fee09fdb5a5345b3299abdf8c3bf3510ecbb145a/26.2.json)
