# Actual local client/server excerpts

Selected lines; source file hashes are recorded in observations.json.

## game-local-a

```text
PID=493
java -Xmx4G -Xms1G -jar /data/minecraft_server.26.2.jar 
351ef0d22edde660c5b278e5bb9f2a3c774b51e37e7cba68f6527e04128c1c96  /proc/493/exe
openjdk version "25.0.5.1" 2026-11-17 LTS
OpenJDK Runtime Environment Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS)
OpenJDK 64-Bit Server VM Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS, mixed mode, sharing)
```

Precreated markers (unchanged during worker START):

```json
{
  "run_id": "run-cdbcc861a26d4f389f8e6bac444108dc",
  "game_marker": "\"game-local-a|generation5|host7|writer3\"",
  "world_marker": "\"world-3809de580ba9406ebae4254af45e9241\"",
  "run_marker": "\"run-cdbcc861a26d4f389f8e6bac444108dc|request-1|revision1\""
}
```

```jsonl
{"value":1,"event":"game_login"}
{"value":{"local_port":34606,"remote_port":25565},"event":"connection"}
{"value":1,"event":"position_ack"}
{"value":{"components":{},"CustomName":"\"game-local-a|generation5|host7|writer3\"","Items":[]},"event":"nbt_101"}
{"value":{"components":{},"CustomName":"\"world-3809de580ba9406ebae4254af45e9241\"","Items":[]},"event":"nbt_102"}
{"value":{"components":{},"CustomName":"\"run-cdbcc861a26d4f389f8e6bac444108dc|request-1|revision1\"","Items":[]},"event":"nbt_103"}
{"value":true,"event":"complete"}
{"value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}","event":"disconnected"}
```

```text
[13:55:52] [Server thread/INFO]: Starting minecraft server version 26.2
[13:56:02] [Server thread/INFO]: Worker0[/127.0.0.1:34606] logged in with entity id 1 at (-9.5, -60.0, 4.5)
[13:56:02] [Server thread/INFO]: Worker0 joined the game
[13:55:52] [Server thread/INFO]: Starting minecraft server version 26.2
[13:56:02] [Server thread/INFO]: Worker0[/127.0.0.1:34606] logged in with entity id 1 at (-9.5, -60.0, 4.5)
[13:56:02] [Server thread/INFO]: Worker0 joined the game
```

## game-local-b

```text
PID=491
java -Xmx4G -Xms1G -jar /data/minecraft_server.26.2.jar 
351ef0d22edde660c5b278e5bb9f2a3c774b51e37e7cba68f6527e04128c1c96  /proc/491/exe
openjdk version "25.0.5.1" 2026-11-17 LTS
OpenJDK Runtime Environment Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS)
OpenJDK 64-Bit Server VM Temurin-25.0.5.1+2 (build 25.0.5.1+2-LTS, mixed mode, sharing)
```

Precreated markers (unchanged during worker START):

```json
{
  "run_id": "run-9cd29339f76d4ce388afee85a9322bd6",
  "game_marker": "\"game-local-b|generation5|host7|writer3\"",
  "world_marker": "\"world-a99ab97fff364fa3b5507501fd4ca343\"",
  "run_marker": "\"run-9cd29339f76d4ce388afee85a9322bd6|request-1|revision1\""
}
```

```jsonl
{"event":"game_login","value":1}
{"event":"connection","value":{"remote_port":25566,"local_port":44500}}
{"event":"position_ack","value":1}
{"event":"nbt_101","value":{"components":{},"CustomName":"\"game-local-b|generation5|host7|writer3\"","Items":[]}}
{"event":"nbt_102","value":{"components":{},"CustomName":"\"world-a99ab97fff364fa3b5507501fd4ca343\"","Items":[]}}
{"event":"nbt_103","value":{"components":{},"CustomName":"\"run-9cd29339f76d4ce388afee85a9322bd6|request-1|revision1\"","Items":[]}}
{"event":"complete","value":true}
{"event":"disconnected","value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}"}
```

```text
[13:55:50] [Server thread/INFO]: Starting minecraft server version 26.2
[13:55:57] [Server thread/INFO]: Worker1[/127.0.0.1:44500] logged in with entity id 1 at (10.5, -60.0, 4.5)
[13:55:57] [Server thread/INFO]: Worker1 joined the game
[13:55:50] [Server thread/INFO]: Starting minecraft server version 26.2
[13:55:57] [Server thread/INFO]: Worker1[/127.0.0.1:44500] logged in with entity id 1 at (10.5, -60.0, 4.5)
[13:55:57] [Server thread/INFO]: Worker1 joined the game
```
