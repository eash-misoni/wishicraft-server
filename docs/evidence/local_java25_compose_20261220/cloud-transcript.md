# Cloud Compose qualification log excerpts

Selected lines only. Raw SHA-256 values are recorded in cloud-observations.json. No password files or server.properties are included.

## op-compose-first

```text
PID=302
java -Xmx4G -Xms1G -jar /data/minecraft_server.26.2.jar 
351ef0d22edde660c5b278e5bb9f2a3c774b51e37e7cba68f6527e04128c1c96  /proc/302/exe
openjdk version "25.0.5.1" 2026-11-17 LTS
OpenJDK Runtime Environment Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS)
OpenJDK 64-Bit Server VM Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS, mixed mode, sharing)
/data 993:993:750
/run/secrets/rcon-password 993:993:400
/data/.rcon-cli.env 993:993:600
/data/.rcon-cli.yaml 993:993:600
```

```text
[init] Running as uid=993 gid=993 with /data as 'drwxr-x--- 3 993 993 4096 Dec 20 13:03 /data'
[0;39m[init] Successfully setup vanilla Minecraft version 26.2
[13:03:41] [Server thread/INFO]: Starting minecraft server version 26.2
[13:03:42] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:03:48] [Server thread/INFO]: CompFirst[/127.0.0.1:34450] logged in with entity id 42 at (1.5, -60.0, -8.5)
[13:03:48] [Server thread/INFO]: CompFirst joined the game
[13:03:50] [Server thread/INFO]: [CompFirst: Modified block data of 2, 64, 0]
[13:03:51] [Server thread/INFO]: CompFirst lost connection: Disconnected
[13:03:51] [Server thread/INFO]: CompFirst left the game
[13:03:51] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:03:51] [Server thread/INFO]: [Rcon: Saved the game]
[13:03:51] [Server thread/INFO]: Stopping server
[13:03:52] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
2026/12/20 13:03:51 Stopping with rcon-cli
[13:03:41] [Server thread/INFO]: Starting minecraft server version 26.2
[13:03:42] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:03:48] [Server thread/INFO]: CompFirst[/127.0.0.1:34450] logged in with entity id 42 at (1.5, -60.0, -8.5)
[13:03:48] [Server thread/INFO]: CompFirst joined the game
[13:03:50] [Server thread/INFO]: [CompFirst: Modified block data of 2, 64, 0]
[13:03:51] [Server thread/INFO]: CompFirst lost connection: Disconnected
[13:03:51] [Server thread/INFO]: CompFirst left the game
[13:03:51] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:03:51] [Server thread/INFO]: [Rcon: Saved the game]
[13:03:51] [Server thread/INFO]: Stopping server
[13:03:52] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

```jsonl
{"event":"game_login","value":42}
{"event":"position_ack","value":1}
{"event":"nbt_101","value":{"components":{},"CustomName":"\"wishicraft-compose-A-882c83e8-6f28-4190-8d2d-d6381f65391c\"","Items":[]}}
{"event":"nbt_102","value":{"components":{},"CustomName":"\"progress-before-client\"","Items":[]}}
{"event":"chat","value":"TranslatableComponentImpl[children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}, key\u003dcommands.data.block.modified, fallback\u003dnull, args\u003d[TranslationArgumentImpl[value\u003d2], TranslationArgumentImpl[value\u003d64], TranslationArgumentImpl[value\u003d0]]]"}
{"event":"nbt_103","value":{"components":{},"CustomName":"\"progress-after-client\"","Items":[]}}
{"event":"complete","value":true}
{"event":"disconnected","value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}"}
```

## op-compose-restart

```text
PID=297
java -Xmx4G -Xms1G -jar /data/minecraft_server.26.2.jar 
351ef0d22edde660c5b278e5bb9f2a3c774b51e37e7cba68f6527e04128c1c96  /proc/297/exe
openjdk version "25.0.5.1" 2026-11-17 LTS
OpenJDK Runtime Environment Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS)
OpenJDK 64-Bit Server VM Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS, mixed mode, sharing)
/data 993:993:750
/run/secrets/rcon-password 993:993:400
/data/.rcon-cli.env 993:993:600
/data/.rcon-cli.yaml 993:993:600
```

```text
[init] Running as uid=993 gid=993 with /data as 'drwxr-x--- 8 993 993 4096 Dec 20 13:03 /data'
[0;39m[init] Successfully setup vanilla Minecraft version 26.2
[13:04:24] [Server thread/INFO]: Starting minecraft server version 26.2
[13:04:25] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:04:28] [Server thread/INFO]: CompRestart[/127.0.0.1:54368] logged in with entity id 22 at (-7.5, -60.0, 4.5)
[13:04:28] [Server thread/INFO]: CompRestart joined the game
[13:04:30] [Server thread/INFO]: CompRestart lost connection: Disconnected
[13:04:30] [Server thread/INFO]: CompRestart left the game
[13:04:30] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:04:30] [Server thread/INFO]: [Rcon: Saved the game]
[13:04:30] [Server thread/INFO]: Stopping server
[13:04:31] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
2026/12/20 13:04:30 Stopping with rcon-cli
[13:04:24] [Server thread/INFO]: Starting minecraft server version 26.2
[13:04:25] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:04:28] [Server thread/INFO]: CompRestart[/127.0.0.1:54368] logged in with entity id 22 at (-7.5, -60.0, 4.5)
[13:04:28] [Server thread/INFO]: CompRestart joined the game
[13:04:30] [Server thread/INFO]: CompRestart lost connection: Disconnected
[13:04:30] [Server thread/INFO]: CompRestart left the game
[13:04:30] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[13:04:30] [Server thread/INFO]: [Rcon: Saved the game]
[13:04:30] [Server thread/INFO]: Stopping server
[13:04:31] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

```jsonl
{"value":22,"event":"game_login"}
{"value":1,"event":"position_ack"}
{"value":{"components":{},"CustomName":"\"wishicraft-compose-A-882c83e8-6f28-4190-8d2d-d6381f65391c\"","Items":[]},"event":"nbt_101"}
{"value":{"components":{},"CustomName":"\"progress-after-client\"","Items":[]},"event":"nbt_102"}
{"value":true,"event":"complete"}
{"value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}","event":"disconnected"}
```
