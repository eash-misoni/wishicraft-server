# Dedicated connection evidence — verifier-only proposal

## 設計趣旨と実装前の選択

START-001、STA-001/002/003 の専用 slice。要求値の反映や MOTD では現在の実行を証明できない。
独立した run 発行者と接続観測者を、信頼できる設定に明示した別々の公開鍵で検証する。
既存依存 PyNaCl の Ed25519 を使い、独自暗号・鍵管理サービスは作らない。
署名は発行元と改竄耐性を確認するだけで、虚偽を発行する trusted issuer や侵害を修復しない。

検証対象は Game、明示 world ID/world 世代、host instance/host 世代、writer/backend 版、
START request ID/操作版、deployment/account/region/namespace、接続先の literal IP/port。
検証者が新規発行した256-bit challenge、発行時刻/30秒以内の期限、接続記録の SHA-256 digest
も両発行者が署名し、一致を要求する。run 発行者は要求をそのまま署名せず自分の観測と照合し、
接続観測者は同じ接続の記録を独立に得る必要がある。この取得・認証フローは今回決めない。

canonical JSON に固定 domain separator を付けた bytes を Ed25519 で署名する。
payload 内の鍵や発行元指定を信用せず、role ごとに固定した設定だけで検証する。
発行元/domain、全 target、nonce、接続 digest、期限、証拠 level を厳密に確認する。
challenge は検証試行で一回だけ消費し、並行再利用を拒否する。検証者再起動で未処理 challenge
を引き継がず、古い応答を拒否する。永続 replay ledger や失効/鍵 rotation は後続。
検証時には信頼できる現在の登録/操作 snapshot も必須とし、challenge 発行後に world/run/
接続先が更新されていれば期限内でも拒否する。snapshot を証拠自身から反映しない。
観測後の競合は worker の最終 CAS でも拒否する。証拠と実世界を原子的に固定する保証ではない。

Java status、synthetic login、実 login acceptance、player joined は異なる level とする。
今回の fixture は **synthetic login** だけ。Java status を login/join に読み替えない。
検証器の正常系は署名付き合成証拠の検証であり、実 Minecraft の login 成功ではない。
実接続の証拠元・信頼 anchor・資格検証が未実装なので、application readiness は false を保つ。
test-only worker harness だけが検証済み synthetic login と独立 Java status から model RUNNING
へ進める。これを実 runtime に接続しない。

今回確定しないもの: 実 issuer の所在/認証、鍵生成・秘密配布・失効、login client の認証/
MOD handshake、実 world 内 player join の確認元、検証 AWS account の値と権限。
既存 Lambda/CDK/設定/IAM、未作成ホスト、退避、STOP/RESET は変更しない。

[PyNaCl Ed25519 の標準署名 API](https://pynacl.readthedocs.io/en/latest/signing/)。

## worker 経由のローカル統合

`tests.dedicated_connection_fixture` と `tests.integration.dedicated_connection_local` は test-only。
A/B を別々の loopback endpoint と別々の fixture issuer に結び付け、並行 START 受付、
EC2 running の合成観測、独立した Java status、今回の署名付き synthetic-login、model RUNNING
の順を検証する。実 Minecraft login を実装・観測したものではない。status-only、部分証拠、
timeout、旧操作、他 world の issuer では完了しない。C の受付も検証し、2台を上限にしない。
合成証拠の接続 digest も固定の label から作らず、loopback peer が取得した今回の
handshake/status/ping 記録（テスト用 peer では今回の ping）から作る。再接続の fresh nonce
で記録が変わることを検証する。これは login/join の証明へ格上げしない。

## 測定準備と再現コマンド

起点は **START リクエスト受付**、終点は **対象 world にプレイヤーが実際に入れた時刻**。
EC2 running、Java status、接続確認、player join は別 event とし、前3つを終点へ代入しない。
通常起動は2分目標・5分上限。A/B同時試験は干渉確認の一ケースで、台数の固定上限ではない。
world/run ごとに計測を分け、時計・受付/各観測時刻の出典と精度、失敗/未到達も保持する。
実計測ではログだけから join を認定せず、資格検証した player 側と server/world 側の証拠を要する。

```sh
tools/dev-env run -- uv run python -m tests.integration.dedicated_connection_local --output /tmp/NEW_UNIQUE_OUTPUT
```

output directory は未作成の専用 path を選ぶ。`qualification.json` に合成試験結果と
計測 schema のリハーサルを出力する。A=90秒、B=240秒は **固定した合成値** であり実測ではない。
実測 field は常に null、実 player join は false。synthetic outcome にだけ2分/5分判定を付ける。
署名鍵・signature・nonce・認証情報は出力しない。新しいキー/challenge を使っても結果 schema と
合成時刻は再現できる。実測値は今回0件である。

### 別アカウント検証へ進む前の必要条件

- ユーザー指定の検証 account/region/namespace と caller identity、対象 world/host/binding の正本。
- 発行者と独立 player 観測者の実装・信頼 anchor・資格検証、侵害/rotation/失効/再利用対策。
- 実 Minecraft version/MOD の login/プレイヤー参加確認方法と、join 証拠を今回の接続へ結合する仕様。
- 最小権限、予算上限、監視、テスト data/world の来歴、保存/backup、停止・復旧・cleanup 計画。
- 明示承認の対象: account 接続、IAM/鍵・秘密配布、EC2/EBS 等の作成/起動と課金、ネットワーク/
  DNS/公開設定、配布、実 player 接続、停止/cleanup や data 操作。コード PR の承認で代用しない。

今回これらの値や認証フローを決定せず、AWS/Discord/SNS/実 Minecraft へ接続しない。
