# Dedicated START — real local join integration (test-only)

START-001/003/005 の焦点を絞った積み重ね。base は未マージの下書き #29
`7aa20ac7dac3be9b985d9923d773acb53bf75e90`。
#30 `081cb8fac6cf0afffa89d6b942c2cc1bef4e5d2c` からは実 client、固定ビルド手順、
local join gate と標準 image 起動の fixture 方式を必要な範囲だけ再利用した。
両下書きのブランチ・本文・状態は変更しない。新 PR は #29 のブランチを base とする依存 PR で、単独で main へ統合する準備完了ではない。

## 承認済みの接続名方針（設計・テスト条件のみ）

- 新方式では world ごとの接続名を固定する。固定名は固定 IP ではない。
- 外部向け IPv4 は起動中だけ割り当て、停止中に保持しない。EIP の恒久保持を導入しない。
- 名前解決結果は接続候補であり、Game/world/run の証明ではない。新 run では現在の endpoint と run を再照合する。

今回の `FixedNameResolver` は差し替え可能な dictionary fixture。
同じ `a.world.local.test` に後続 run の別 literal IP/port を設定し、前 run を表す合成観測を渡しても
同じ worker が WAITING を返し、成功時刻を記録しないことを unit test で確認する。
この後続 run は model fixture であり、実 A 再起動や DNS 到達・TTL/cache/伝播・IPv4 割当/解放の試験ではない。
DNS/AWS/network 基盤や STOP の新機能は実装しない。

## 観測と昇格の境界

`StoppedHostWorker`、本来の署名 verifier、発行コード、暗号構成、既存 readiness 条件は変更しない。
新 adapter は `tests.dedicated_real_join` の test-only。次の3段を区別する。

1. 修正済み固定 Vanilla 26.2 / 標準 image entrypoint に実 protocol client が参加し、
   事前作成した Game / world / 今回 run の3つの chest NBT を読み取る。
   今回の container/start 時刻、client entity ID、player、TCP source port と server の同じ join 記録を照合する。
2. 既存の `LocalAuthority` を各 Game の固定 target に対して起動前に構成し、既存 verifier で通常通り検証する。
   fixture claim の level は **synthetic-login のまま**。digest の入力は今回の client/server 観測記録。
   実 join を観測しても、この test issuer を production observer として資格認定したことにはしない。
3. このテスト内でだけ、照合と既存 fixture 検証を通った結果を worker の `MinecraftObservation` へ渡す。
   memory Store の model RUNNING / test-ready は本番 application readiness の証明ではない。

出力は `raw_real_minecraft_join_observed=true` と同時に
`fixture_claim_assurance=synthetic-login`、`verified_claim_real_player_join=false`、
`production_attester_qualified=false`、`production_application_readiness=false` を明示する。
本物の発行者・観測者の認証、鍵配布/失効、production login/署名、AWS/Discord への接続は未実装・対象外。

## 並行 worker 試験

- A/B の world は別ディレクトリ・network none・別 loopback port。公開 port はない。
  world と3マーカーは準備用 process で作成・保存・停止し、worker の START 中に書き直さない。
- A/B を同じ `StoppedHostWorker.advance` から並行受付。各 `request_start` は実標準 Compose 起動を1回だけ行う。
  EC2 状態の代わりに Docker lifecycle に対応する fixture host state を使う。EC2 実測ではない。
- サーバーと Java status が正常なだけでは、両操作とも ACCEPTED / pending のまま。
- A の probe は受付後、観測承認前の Event で保留する。有界 `wait` で到達を確認した後に B を実参加まで進める。
  B の完了時、A の Future が未完了、dispatch=ACCEPTED、active operation 不変、成功時刻なしを要求する。
- B の実観測を A の probe へ誤投入した場合も worker は WAITING。A を完了させず、成功時刻を作らない。
  その後 gate を解放し、A の正しい client による参加で完了する。
- 同じ操作の再確認後も各 Game の実行要求は1回。C の既存受付 test を維持し、2 world を上限として実装しない。

待機は条件付き・有界。`finally` で gate を解放し、実 client 完了後に保存・正常停止・container 削除、
合成 runtime secret の削除を行う。controller の全体 lock を probe 中に保持しない。
STOP は fixture cleanup に既存手順を使うだけで、新方式の STOP を実装していない。

## 測定の意味

準備用起動を除外し、local fixture が操作を Store へ受付けて worker 入口を呼ぶ直前を起点にする。
client invocation、実観測の受信、model 承認を別 field にする。
実 join は invocation〜観測受信の区間内であり、`elapsed_upper_bound_ms` はその上限。
controller の monotonic clock だけを差分に使い、server UTC と混ぜない。
意図的な A の gate 待機、Docker/ローカル環境の時間も含む。AWS の実起動時刻・実測値や運用 SLO には読み替えない。
既存 `SyntheticStartTimeline` の合成リハーサル結果も変更しない。

## 再現と依存

通常 CI は固定 source と checksum 検証済み JDK 21 から client をビルドする。
MCProtocolLib source は `029f4376f432a5977597fda7d71bc6a9589a130b` / protocol 776。
server は Vanilla 26.2、jar size 60894273 / SHA-256
`cdacdfb25898de5e4b4b0e5ddcc2722f77067e46605709c2d886c000ebb63ec5`。
image は linux/amd64
`ghcr.io/itzg/minecraft-server:2026.11.1-java25@sha256:d730a1978d4a0e5ae5852784a29e4692864a051a47ba9ef8e43228c9bbafb3e2`。

```sh
tools/dev-env run -- uv run --frozen python -m tests.integration.dedicated_real_client_start \
  --output /tmp/NEW_UNIQUE_REAL_JOIN_OUTPUT
```

output は未作成の専用 root。証跡はその `evidence/` のみ。world、password、CLI credential file、
server.properties、署名鍵・署名・challenge は公開 artifact に含めない。
公式取得済み jar と image-helper installed cache 形式を使うため、初回オンライン取得の qualification ではない。
Cloud の再現では、固定 source を確認した既存依存 cache を次の明示 option で再利用できる。
`--dependency-classpath FILE --dependency-root DIR --server-jar FILE`。
Java client 自体はこのブランチの source を再コンパイルする。旧 client の実行結果を再利用しない。

[ローカル実測 JSON](../evidence/dedicated_real_client_start_20261220/observations.json) と
[実 client/server 抜粋](../evidence/dedicated_real_client_start_20261220/transcript.md) を参照。
同じ HEAD の通常 CI の `dedicated-real-client-start` job はこの実試験を再実行し、結果 JSON をログと artifact に出す。

## ローカル結果（2026-12-20）

v3 で A/B とも実 JVM Temurin 25.0.5.1+2 / Vanilla 26.2 を確認し、別々の事前マーカーを実 client で読み、
同じ接続の player/entity/source port を server 記録と照合した。B 承認→A 保留確認→A client 起動の順序を
controller clock で確認。各 Game の実行要求は1回。受付から観測受信の上限は B 50.147 秒、A 55.393 秒
（意図的な gate 待機込み）。status-only と B→A 誤投入は成功時刻なし。

初回 v1 は container 内の status collector に project Python 依存がなく gate 到達を確認できず不合格。
v2 は image の `mc-monitor status --help` が exit 2 になるため bootstrap で停止。
標準 image に同梱の status tool と実 status 終了値を使うよう fixture を直し、別の新規 root の v3 で全体を再実行した。
両失敗 run も container cleanup 済みで、成功証跡として数えない。

ローカルの full pytest は **2489 passed**。最新の追加 unit /既存 worker / C 受付を含む対象群は37 passed。
Ruff check/format、全321 source files の mypy、既存 control-plane dev/phase8 の offline CDK synth が成功。
production source / configuration / dedicated worker は #29 から差分なし。

正常保存・停止を経て test container / helper を削除し、runtime 合成 credential file を削除。
公開 port なし、host の25565/25566/25575待受なし。保護された使い捨て world データはローカルに残し、公開証跡へ含めない。
新方式 START の AWS adapter、production observer、通常ユーザーの認証済み client、実 DNS と外部 IPv4 lifecycle は未検証。
