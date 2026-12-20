import java.net.InetSocketAddress;
import java.util.concurrent.*;
import com.google.gson.Gson;
import net.kyori.adventure.text.Component;
import org.cloudburstmc.math.vector.Vector3i;
import org.geysermc.mcprotocollib.network.*;
import org.geysermc.mcprotocollib.network.event.session.*;
import org.geysermc.mcprotocollib.network.factory.ClientNetworkSessionFactory;
import org.geysermc.mcprotocollib.network.packet.Packet;
import org.geysermc.mcprotocollib.protocol.*;
import org.geysermc.mcprotocollib.protocol.packet.ingame.clientbound.*;
import org.geysermc.mcprotocollib.protocol.packet.ingame.clientbound.entity.player.*;
import org.geysermc.mcprotocollib.protocol.packet.ingame.clientbound.level.*;
import org.geysermc.mcprotocollib.protocol.packet.ingame.serverbound.*;
import org.geysermc.mcprotocollib.protocol.packet.ingame.serverbound.level.*;

public class QualificationClient {
  static final Gson gson = new Gson();
  static synchronized void event(String type, Object value) {
    System.out.println(gson.toJson(java.util.Map.of("event", type, "value", value)));
    System.out.flush();
  }
  public static void main(String[] args) throws Exception {
    String player=args[0]; boolean mutate=Boolean.parseBoolean(args[1]);
    CountDownLatch done=new CountDownLatch(1);
    var queries=new ConcurrentHashMap<Integer, CompletableFuture<String>>();
    var positioned=new CompletableFuture<Void>();
    ClientSession client=ClientNetworkSessionFactory.factory()
      .setRemoteSocketAddress(new InetSocketAddress("127.0.0.1",25565))
      .setProtocol(new MinecraftProtocol(player)).create();
    client.addListener(new SessionAdapter() {
      public void packetReceived(Session session, Packet packet) {
        if(packet instanceof ClientboundLoginPacket p) event("game_login",p.getEntityId());
        if(packet instanceof ClientboundPlayerPositionPacket p) {
          session.send(new ServerboundAcceptTeleportationPacket(p.getId()));
          event("position_ack",p.getId()); positioned.complete(null);
        }
        if(packet instanceof ClientboundChunkBatchFinishedPacket) session.send(new ServerboundChunkBatchReceivedPacket(8));
        if(packet instanceof ClientboundTagQueryPacket p) {
          event("nbt_"+p.getTransactionId(),p.getNbt()==null?"null":p.getNbt());
          var q=queries.get(p.getTransactionId()); if(q!=null) q.complete(p.getNbt()==null?"null":p.getNbt().toString());
        }
        if(packet instanceof ClientboundSystemChatPacket p) event("chat",p.getContent().toString());
      }
      public void disconnected(DisconnectedEvent e) {
        event("disconnected",e.getReason().toString());
        if(e.getCause()!=null) e.getCause().printStackTrace(); done.countDown();
      }
    });
    client.connect();
    try {
      positioned.get(40,TimeUnit.SECONDS); Thread.sleep(1500);
      query(client,queries,101,0);
      query(client,queries,102,2);
      if(mutate) {
        client.send(new ServerboundChatCommandPacket("data merge block 2 64 0 {CustomName:'\"progress-after-client\"'}"));
        Thread.sleep(1000); query(client,queries,103,2);
      }
      event("complete",true);
    } finally { client.disconnect(Component.text("qualification finished")); done.await(5,TimeUnit.SECONDS); }
    System.exit(0);
  }
  static void query(Session c, ConcurrentHashMap<Integer,CompletableFuture<String>> queries,int id,int x) throws Exception {
    var q=new CompletableFuture<String>(); queries.put(id,q);
    c.send(new ServerboundBlockEntityTagQueryPacket(id,Vector3i.from(x,64,0)));
    q.get(15,TimeUnit.SECONDS);
  }
}
