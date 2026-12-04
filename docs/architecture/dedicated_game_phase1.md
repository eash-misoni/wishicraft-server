# Game別EC2: 検証用の境界と状態モデル (Phase 1)

接続証拠と測定準備の verifier-only proposal は
[Dedicated connection evidence](dedicated_connection_evidence.md) を参照する。
実 issuer/login/player join の資格検証は未実施で、既存の fail-closed 境界は維持する。

この段階はリポジトリ上の契約とテストだけ。新規モデルは従来のLambda配布物に含めない。既存環境の SYS-002（単一実行）、
既存の設定・CDK入口・API・Discord・実行経路は変更しない。新しいAWSリソースや
権限、DNS、認証情報は作成・検証しない。

## 環境の境界

`infrastructure.dedicated.deployment.validate_sandbox` は要求値と、信頼できる設定から渡される
期待値の環境・アカウント・リージョン・名前空間がすべて一致する場合のみ通す。
どれも省略できず、別アカウントの `dedicated-sandbox` /
`wc2-sandbox` 系以外は対象外。従来の `dev` は実利用環境であり、既定値にしない。
この関数は本番を配布できる入口ではない。

拒否する境界は、リポジトリにある実利用アカウントと既存Data EBS・VPC・
サブネット・ホストゾーン、Parameter Storeの旧名前空間とDNS名。
秘密値は読まず、候補パスは検証環境の名前空間配下、候補DNS名は検証子ゾーン
配下に限る。ハードコードした実利用のIDや接続先を複製しない。実AWSの
Caller Identity・所有権・権限・tagの照合は後続であり、この検査では代替できない。

## Game単位の実行契約

- 別Gameの起動受付は独立し、A/B/Cを同時に受理できる。台数の固定上限や
  ワールド間の操作ロックは置かない。AWS側の容量不足等は後続の実行境界で扱う。
- 同一Gameの別操作は進行中に受理しない。同じ割当て・要求ID・操作の再送では
  同じ受付記録を返す。要求IDは受付側で実行者と要求に結び付けて渡す。
- 操作結果はGame・world世代・host世代・backendの割当て版・操作版で照合する。
  heartbeatは成功した現在の起動に紐づけ、連番が後退する更新は不採用とする。
  不明な結果はUNKNOWNとして受付を保持し、停止・削除へ推測で遷移しない。
- hostの廃棄を受理するには、保存済みの停止確認、対象Gameと世代に対応する
  完了済みSnapshotと復元用manifest、保持指定なしが必要。manifestは最新の保存版
  （正常STOPの操作版）に結びつける。同じhostでも以前の保存点では廃棄できない。
  結果確認後に
  host世代を更新する。保持指定・現状態・証跡は実操作直前にも再検証する
  必要があり、このモデルをAWSの検証済み証跡として使わない。
- backend切替は保存済みの停止または確認済みの不在、操作なし、旧割当て版の
  一致を要求する。実際の移行では旧writerを先に停止してから、保存先で
  割当ての条件付き更新（CAS）を行う。割当て版が古い処理は新writerと併存させない。

モデルは単一Gameの純粋な遷移。テスト内の受付記録は永続テーブルの設計ではない。
競合する同時要求の条件付き書込み、実保存確認、操作結果の再照合、RESET、
復元、DNS、自動退避スケジュール、利用者向け画面・権限は後続の作業とする。

## 登録済みの停止ホストを起動する worker

`infrastructure.dedicated.stopped_start` は、既存のSTART受付と、同じGame・world世代・
host世代・writer版に紐づく検証用ホストを持つ場合だけ進める。実行前に検証アカウント・
リージョン・名前空間・登録インスタンスを照合し、ホストが現在STOPPEDであることを確認する。

- 副作用の前に操作と対象を条件付きで照合し、START送信権を一度だけ確保する。
  応答が不明、または確保後にworkerが中断した場合は、同じ操作を自動再送しない。
- 起動要求の受理と完了を分ける。後続の観測で同じホストのEC2が起動し、現在の
  操作・Gameに対応するMinecraftの接続確認が取れた場合だけRUNNINGにする。
  ただのポート開放やEC2起動だけでは完了にしない。
- 保存先の条件付き更新、実AWSへの接続、Minecraft確認側の識別・再試行・タイムアウト、
  不明状態からの復旧は後続。現段階はポートと模擬テストだけで、既存配布や実AWSに繋がない。
  未作成／退避済みホスト、新規作成、DNS、STOP、RESET、Discord／Webも対象外。

## EC2 START アダプター（未接続の repository slice）

`infrastructure.dedicated.ec2_start.Ec2StartAdapter` は上記 worker のポートを実装する。
SYS-001、STA-001/003 の検証用 slice であり、旧方式の SYS-002 や本番契約は変更しない。
呼出側が信頼できる設定から渡す完全な `RegisteredHost` と sandbox 期待値を固定し、
worker の記録だけを登録情報の正本にしない。STS と EC2 は注入された信頼できる
SDK session の同じ固定 credential snapshot を使用する。既定の profile や認証はここで選ばない。

- 環境・namespace・登録 binding/instance、client region、STS の Account を照合する。
  DescribeInstances は明示 instance ID 一件だけを要求し、返却 instance と reservation
  OwnerId の完全一致を要求する。空・重複・ページ継続は拒否する。
- worker の claim 後、送信直前にも同じ照合と STOPPED 観測を繰り返す。
  不一致や観測失敗では書き込まない。claim 後なら claim を保持し、次の advance は
  UNCERTAIN となる。照合と AWS 操作を原子的にする保証ではない。
- SDK client は `standard` / `total_max_attempts=1`、connect/read timeout 各2秒。
  環境の retry 設定より優先し、設定済み endpoint の環境変数からの暗黙上書きを無効にする。
  StartInstances は一件だけ送信し、SDK 内を含め再送しない。サービスエラー・通信失敗・
  不正な応答は成否不明として worker の UNCERTAIN に渡す。正常な同一 instance の
  stopped → pending/running 応答は受付だけで、WAITING を返す。
- EC2 が running になっても、別途注入した Minecraft proof がない限り RUNNING にしない。
  Minecraft 確認の実装・永続ストア・実環境の tag/IAM 検証・権限設計・配布入口との接続・
  credential 更新時の client 再構成・不明状態の復旧は後続。アダプター単独で呼ばず、
  永続 CAS を実装した worker として接続するまで実運用可能とは扱わない。

テストは仮資格情報だけを使い、非 loopback 接続を禁止する。実 Boto3 client が
ローカル HTTP fixture に送る 5xx・read timeout・不正 XML を注入し、START の HTTP
一回、UNCERTAIN、同じ操作の再 advance で送信ゼロを確認する。正常受付・Minecraft
未確認時の WAITING・各照合不一致での書込みゼロも worker 経由で確認する。

仕様参照:
[Botocore retry 設定](https://docs.aws.amazon.com/botocore/latest/reference/config.html)、
[StartInstances 応答](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/start_instances.html)、
[DescribeInstances 所有者](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/describe_instances.html)、
[GetCallerIdentity Account](https://docs.aws.amazon.com/boto3/latest/reference/services/sts/client/get_caller_identity.html)。

## START 状態の永続化候補（専用 DynamoDB アダプター）

既存 repository の条件付き DynamoDB 方針に合わせ、`DynamoStartStore` を隔離する。
実テーブルは作らず、既存テーブルへ接続しない。候補 schema は文字列 partition key
`game_id` と version 1 の canonical JSON `record`。専用 namespace 配下の明示 table 名と
single-attempt/期待 region の SDK client を注入し、Game・host・操作の完全 binding を保存する。
client のアカウント・テーブル所有者/IAM の実検証と接続は未実装であり、namespace 名だけを
所有権の証明とはしない。実運用の資格情報や共有テーブルを渡す入口は追加しない。

- 初期登録は `attribute_not_exists(game_id)`。同一 Game の登録を置き換えない。
- 読取りは strongly consistent。CAS は保存済み canonical JSON 全体と `before` の完全一致を
  DynamoDB の条件式で要求し、世代・writer・操作・dispatch・host 等の古い更新を拒否する。
- 遷移は UNSENT → CLAIMED → ACCEPTED → COMPLETE、または CLAIMED → UNCERTAIN だけ。
  CLAIMED/UNCERTAIN を UNSENT に戻さず、claim 応答喪失でも再起動後の再発行を許可しない。
  条件不成立と通信等の成否不明を区別する。成否不明の write は再送せず readback を要求する。
- 完了記録の削除・TTL・次の START への再初期化・admission/STOP との結合・schema migration は
  後続。record は350,000 bytesで拒否する。履歴を暗黙に削って通さない。

SDK Stubber で strongly consistent read と完全 CAS の実パラメータを確認し、ローカルの
atomic conditional-item model で並行 claim の成功1件、古い binding の拒否、応答喪失後の
adapter 再生成を確認する。実 DynamoDB の統合・durability/障害復旧保証を実証したものではない。
[PutItem の条件付き更新仕様](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_PutItem.html)。

## Minecraft Java 確認と未実装の本人性境界

`JavaStatusProbe` は明示 endpoint/protocol version で Java Server List Ping を行い、
構造を検査した status JSON と新しい8-byte nonce の ping/pong を期限内に要求する。
TCP 接続、ログ、MOTD だけでは成功せず、packet size・VarInt・全体 deadline を制限する。
これは Java status protocol の応答確認までで、login acceptance・MOD 互換性や Game/
host/operation の本人性を証明しない。DNS/endpoint の配置や protocol version の選択も行わない。

現仕様には信頼できる run 証明の発行元・配布経路・検証方式がない。これを想定で補わず、
`UnattestedMinecraftProbe` は登録先一致の protocol 応答を観測しても常に
`accepts_connections=False` を返す。MOTD に正しい識別子が書かれていても、古い操作の
文字列や過去の応答でも本人性を認めない。worker は WAITING を保ち、RUNNING にしない。
「呼出側が渡した識別子をそのまま返す verifier」や任意の真偽 callback を信頼源として追加しない。

後続には、信頼できる実行者が Game/world/host/writer/操作へ結び付けた証明を発行し、
期待 target と現在の nonce/接続へ結合し、失効・再利用・旧 run を拒否できる独立検証契約が必要。
その発行者や credential、既存 runtime/認証への接続は今回確定・実装しない。
この境界を実装・実環境で資格検証するまで Minecraft readiness adapter の完成とは扱わない。

ローカル模擬相手で正常 Java status、新しい ping/pong、replay pong の拒否、TCP-only、
timeout、過大 packet、MOTD 上の別 Game/世代/古い操作・正しい識別子の反映を検証する。
最後の4ケースはいずれも本人性なしで拒否される。実 Minecraft client login、Vanilla/MOD
server、実ネットワーク、実 run 証明の正常系は未検証。
[Java Server List Ping protocol](https://minecraft.wiki/w/Java_Edition_protocol/Server_List_Ping)。
