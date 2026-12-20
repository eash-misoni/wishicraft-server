# 候補 Java 25 image の標準 entrypoint / Compose / Host Runtime 検証

2026-12-20 UTC、既存の下書き PR #30 を継続した追加検証。
開始時の main は `091b1c3b5e35c92f491ff0478cbeefd0c3d25196`、PR head は
`cfaafeabb9986fcf00aa91df5cac44937c0fc764`。
[前回の Java 直接起動](local_java25_world_qualification.md)とは別の検証である。
START-001/003/005、STOP-001/002/003 のローカル/CI 試験に限定し、production qualification へ読み替えない。

## Cloud で実際に通った層

[実測 JSON](local_java25_compose_20261220/cloud-observations.json) と
[ログ抜粋](local_java25_compose_20261220/cloud-transcript.md) を参照。

- `render_boot_time_artifacts` で dev の targeted multi-Game / Vanilla package / RCON 有効 / 公開 port なしの Compose を描画。
  fixture 内だけ候補 image に置換し、通常の `docker compose up --detach --no-build --pull never` を実行した。
- 固定候補は linux/amd64
  `ghcr.io/itzg/minecraft-server:2026.11.1-java25@sha256:d730a1978d4a0e5ae5852784a29e4692864a051a47ba9ef8e43228c9bbafb3e2`。
  image ID は `sha256:6df439c2a1c910e6df957a04dfb905d4ec3de8b37ee1b5d7e297b0054f11ef94`。
- `Entrypoint=["/image/scripts/start"]`、Cmd override なし、WorkingDir `/data` を実 inspect で確認。
  Xms 1G / Xmx 4G / container 6144MiB を維持。Java を直接 launch していない。
- `/run/secrets/rcon-password` は UID/GID **993:993 / 0400 / read-only bind**。
  `/data/.rcon-cli.env` と `/data/.rcon-cli.yaml` は **993:993 / 0600 / nested writable bind**。
  `/data` は 0750、server.properties は 0640。文字列 `RCON_PASSWORD` environment は使っていない。
  合成 password は protected file 内で生成し、値を command argument / 証跡 / PR へ出力しない。
- 稼働中 Minecraft と同じ UID 993 で実 Java process の executable/hash/cmdline/version を取得。
  初回 PID 302、再起動 PID 297 とも **Temurin 25.0.5.1+2-LTS**、実 command は
  `java -Xmx4G -Xms1G -jar /data/minecraft_server.26.2.jar`。
  executable SHA-256 は `351ef0d22edde660c5b278e5bb9f2a3c774b51e37e7cba68f6527e04128c1c96`。
- 同じ固定 MCProtocolLib source / protocol 776 の実 TCP client が参加し、server の player / entity ID と照合。
  識別は `wishicraft-compose-A-882c83e8-6f28-4190-8d2d-d6381f65391c`。
  初回 client が別 block の `progress-before-client` を読み、ゲーム内 command で変更し、
  `progress-after-client` を transaction 103 で読戻した。
- container 内 `rcon-cli save-all flush` が file 設定によって認証・成功したことを確認。
  `docker compose stop --timeout 150` で image の通常停止処理を通し、全 dimensions 保存、exit 0、OOMKilled=false を確認。
  停止済み container を削除後、同じデータを通常の Compose で再起動した。
- 新しい client `CompRestart` は、識別と変更後の進捗の両方を読み取った。
  再起動時に識別設置や進捗変更を再適用していない。

| 実行 | player / entity | container 開始→終了 UTC |
|---|---|---|
| op-compose-first | CompFirst / 42 | 13:03:23.364 → 13:03:52.940 |
| op-compose-restart | CompRestart / 22 | 13:04:06.987 → 13:04:32.087 |

## Cloud の代替と未合格層

- Cloud は非 root / sudo なし。通常のホスト source `/srv/minecraft/games/...` と `/run/wishicraft/...` を作らず、
  新しい専用 root `/workspace/wishicraft-compose-qualification-v3` の source を bind した。
  **container 内の固定 target path と所有者・mode・read-only/writable は維持したが、ホスト source path は同一でない。**
- stock `targeted_runtime.validate_container` は実 metadata で成功。
  一方、stock `apply(START)` は multi-Game の canonical source authority で `TARGET_MISMATCH`、
  stock `validate_persistence` は nested bind の固定 source 比較で `PERSISTENCE_UNPROVEN`。
  判定を変更・迂回していない。**Cloud の直接 Compose 成功を stock host START/STOP 関数の成功とは扱わない。**
- canonical path を隔離 host 内に保持する案も試したが、内部 Docker は
  `failed to mount overlay: invalid argument / driver not supported: overlay2` で起動しなかった。
  試行 container は削除。FUSE device は観測できず、残容量約8.5GBの時点で vfs の追加 image 展開は行っていない。
- Cloud の Compose CLI は **v2.40.3**。stage の固定 Compose v5.4.0 を使用した証明ではない。
- 公式取得済み Vanilla 26.2 jar の size / SHA-1 / SHA-256 を前回確認したものを使用。
  image helper 1.78.3 の通常 `.vanilla-manifest.json` / installed jar 形式を事前配置した。
  標準 entrypoint は `Minecraft version 26.2 is already installed` を経由した。
  初回オンライン取得の成功とは扱わない。
- MC server は network none、port bindings 空。模擬アカウントは offline / static whitelist / test-only OP。
  production authentication / whitelist policy projection は対象外。
- 最初の Cloud fixture は chunk 読込み前の設置結果を確認できず、client NBT が null だったため不合格で保持。
  v3 は新しい world で forceload→設置成功→RCON 読戻しを先行し、実参加を再検証した。
  Minecraft の参加・保存記録は通常起動時の `/data/logs/latest.log` から採取した。

## 通常 CI で追加検証する層

`tests/integration/java25_vanilla_host.py` と Java client fixture を追加し、既存 CI workflow の
`candidate-vanilla-host-qualification` job で実行する。**結果は同じ HEAD の PR checks と
`candidate-vanilla-host-evidence` artifact を参照**。Cloud の固定 source 不一致を合格へ補正するものではない。

- fresh root Linux CI で `/srv/minecraft/games/...`、`/run/wishicraft/...`、`/etc/wishicraft/...` をそのまま使用。
- 通常 renderer と stage 固定 Compose release/checksum を使用し、候補 image の置換は fixture 内だけに限定。
- stock `targeted_runtime.apply` の START / STOP、package / persistence / removal predicates を変更せず呼ぶ。
- stock `rcon-secret-v2.sh` を使用。AWS SSM の取得だけを合成応答へ差し替え、通常のファイル作成・mode・owner・削除を実行。
- systemd 呼出しは通常 Compose up/stop、IMDS/DynamoDB は合成 identity / Operation / lease / Game、
  AL2023/XFS preflight は明示 adapter とする。これらの実ホスト統合を検証済みとはしない。
- offline client のため online-mode を要求する whitelist policy projection は対象外とし、static test whitelist を使用。
- 固定 client source と checksum 検証した user-local JDK 21 で client を build。
  実参加→変更→stock host STOP 内の認証付き RCON 保存→正常 exit / persistence検査 / container削除 /
  stopped receipt→新しい stock START→別 client から残存確認を要求する。
- secret value を artifacts / logs へ保存せず、sanitized result / receipts / server/clientログ / runtime版を採取する。
  cleanup は保存・正常停止・container削除・secret削除・host listener不在を確認する。

既存 `targeted_runtime_docker.py` は旧 image と文字列 RCON の別試験であり、この候補の証明へ転用しない。
既存 dev/prod pin、既存 world、PR #29、AWS/Discord、公開 port、merge/deploy/課金設定には変更なし。
学習 Wiki は Codex Cloud / 出力先なしのため規定どおり skip。
