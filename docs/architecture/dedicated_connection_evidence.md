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
