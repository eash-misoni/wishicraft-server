# Server/client log excerpts (2026-12-20 UTC)

These are selected lines, not complete logs. Original file SHA-256 values are in observations.json.

## prep-A server

```text
[08:04:24] [Server thread/INFO]: Starting minecraft server version 26.2
[08:04:26] [Server thread/INFO]: Done (1.099s)! For help, type "help"
[08:04:26] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:04:27] [Server thread/INFO]: 0, 64, 0 has the following block data: {components: {}, CustomName: '"wishicraft-A-bfd67cac-1366-4caf-971c-c166e252c657"', x: 0, y: 64, Items: [], z: 0, id: "minecraft:chest"}
[08:04:27] [Server thread/INFO]: 2, 64, 0 has the following block data: {components: {}, CustomName: '"progress-before-client"', x: 2, y: 64, Items: [], z: 0, id: "minecraft:chest"}
[08:04:28] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:04:28] [Server thread/INFO]: Saved the game
[08:04:28] [Server thread/INFO]: Stopping server
[08:04:28] [Server thread/INFO]: Saving players
[08:04:28] [Server thread/INFO]: Saving worlds
[08:04:30] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

## prep-B server

```text
[08:05:05] [Server thread/INFO]: Starting minecraft server version 26.2
[08:05:06] [Server thread/INFO]: Done (0.816s)! For help, type "help"
[08:05:06] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:05:08] [Server thread/INFO]: 0, 64, 0 has the following block data: {components: {}, CustomName: '"wishicraft-B-a69b9dc4-aaff-41cb-acc9-edcaa43d8c97"', x: 0, y: 64, Items: [], z: 0, id: "minecraft:chest"}
[08:05:08] [Server thread/INFO]: 2, 64, 0 has the following block data: {components: {}, CustomName: '"progress-before-client"', x: 2, y: 64, Items: [], z: 0, id: "minecraft:chest"}
[08:05:09] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:05:09] [Server thread/INFO]: Saved the game
[08:05:09] [Server thread/INFO]: Stopping server
[08:05:09] [Server thread/INFO]: Saving players
[08:05:09] [Server thread/INFO]: Saving worlds
[08:05:10] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

## A-first server

```text
[08:06:02] [Server thread/INFO]: Starting minecraft server version 26.2
[08:06:03] [Server thread/INFO]: Done (0.492s)! For help, type "help"
[08:06:03] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:06:07] [Server thread/INFO]: QualFirst[/127.0.0.1:48470] logged in with entity id 1 at (-3.5, -60.0, -3.5)
[08:06:07] [Server thread/INFO]: QualFirst joined the game
[08:06:08] [Server thread/INFO]: [QualFirst: Modified block data of 2, 64, 0]
[08:06:10] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:06:10] [Server thread/INFO]: Saved the game
[08:06:10] [Server thread/INFO]: Stopping server
[08:06:10] [Server thread/INFO]: Saving players
[08:06:10] [Server thread/INFO]: Saving worlds
[08:06:11] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

### Client JSON events

```jsonl
{"event":"game_login","value":1}
{"event":"position_ack","value":1}
{"event":"nbt_101","value":{"components":{},"CustomName":"\"wishicraft-A-bfd67cac-1366-4caf-971c-c166e252c657\"","Items":[]}}
{"event":"nbt_102","value":{"components":{},"CustomName":"\"progress-before-client\"","Items":[]}}
{"event":"chat","value":"TranslatableComponentImpl[children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}, key\u003dcommands.data.block.modified, fallback\u003dnull, args\u003d[TranslationArgumentImpl[value\u003d2], TranslationArgumentImpl[value\u003d64], TranslationArgumentImpl[value\u003d0]]]"}
{"event":"nbt_103","value":{"components":{},"CustomName":"\"progress-after-client\"","Items":[]}}
{"event":"complete","value":true}
{"event":"disconnected","value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}"}
```

## A-restart server

```text
[08:06:47] [Server thread/INFO]: Starting minecraft server version 26.2
[08:06:48] [Server thread/INFO]: Done (0.539s)! For help, type "help"
[08:06:49] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:06:51] [Server thread/INFO]: QualRestart[/127.0.0.1:48630] logged in with entity id 1 at (8.5, -60.0, -0.5)
[08:06:51] [Server thread/INFO]: QualRestart joined the game
[08:06:53] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:06:53] [Server thread/INFO]: Saved the game
[08:06:53] [Server thread/INFO]: Stopping server
[08:06:53] [Server thread/INFO]: Saving players
[08:06:53] [Server thread/INFO]: Saving worlds
[08:06:54] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

### Client JSON events

```jsonl
{"value":1,"event":"game_login"}
{"value":1,"event":"position_ack"}
{"value":{"components":{},"CustomName":"\"wishicraft-A-bfd67cac-1366-4caf-971c-c166e252c657\"","Items":[]},"event":"nbt_101"}
{"value":{"components":{},"CustomName":"\"progress-after-client\"","Items":[]},"event":"nbt_102"}
{"value":true,"event":"complete"}
{"value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}","event":"disconnected"}
```

## B-wrong server

```text
[08:07:25] [Server thread/INFO]: Starting minecraft server version 26.2
[08:07:26] [Server thread/INFO]: Done (0.571s)! For help, type "help"
[08:07:27] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:07:30] [Server thread/INFO]: QualWrong[/127.0.0.1:37926] logged in with entity id 1 at (9.5, -60.0, -2.5)
[08:07:30] [Server thread/INFO]: QualWrong joined the game
[08:07:32] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
[08:07:32] [Server thread/INFO]: Saved the game
[08:07:32] [Server thread/INFO]: Stopping server
[08:07:32] [Server thread/INFO]: Saving players
[08:07:32] [Server thread/INFO]: Saving worlds
[08:07:34] [Server thread/INFO]: ThreadedAnvilChunkStorage: All dimensions are saved
```

### Client JSON events

```jsonl
{"value":1,"event":"game_login"}
{"value":1,"event":"position_ack"}
{"value":{"components":{},"CustomName":"\"wishicraft-B-a69b9dc4-aaff-41cb-acc9-edcaa43d8c97\"","Items":[]},"event":"nbt_101"}
{"value":{"components":{},"CustomName":"\"progress-before-client\"","Items":[]},"event":"nbt_102"}
{"value":true,"event":"complete"}
{"value":"TextComponentImpl{content\u003d\u0027qualification finished\u0027, children\u003d[], style\u003dStyleImpl{font\u003dnull, color\u003dnull, shadowColor\u003dnull, decorations\u003dDecorationMap{obfuscated\u003dnot_set, bold\u003dnot_set, strikethrough\u003dnot_set, underlined\u003dnot_set, italic\u003dnot_set}, clickEvent\u003dnull, hoverEvent\u003dnull, insertion\u003dnull}}","event":"disconnected"}
```
