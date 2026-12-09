package callcontrol.infrastructure;

import callcontrol.application.MediaRoomPort;
import callcontrol.domain.CallSession;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.livekit.server.AccessToken;
import io.livekit.server.CanPublish;
import io.livekit.server.CanPublishData;
import io.livekit.server.CanSubscribe;
import io.livekit.server.RoomJoin;
import io.livekit.server.RoomName;
import io.livekit.server.RoomServiceClient;
import java.io.IOException;
import java.time.Duration;
import livekit.LivekitModels;
import okhttp3.OkHttpClient;
import org.springframework.stereotype.Component;
import retrofit2.Call;
import retrofit2.Response;

/**
 * 基于 LiveKit Server SDK 的媒体房间端口适配器，负责房间创建、删除及主叫访问令牌签发。
 */
@Component
class LiveKitMediaRoomAdapter implements MediaRoomPort {

    /** 无人加入时房间自动回收的超时时间（秒） */
    private static final int EMPTY_ROOM_TIMEOUT_SECONDS = 300;
    /** 客户端入房 JWT 令牌有效期 */
    private static final Duration JOIN_TOKEN_TTL = Duration.ofMinutes(2);
    /** 调用 LiveKit 房间管理 API 的整体请求超时时间 */
    private static final Duration ROOM_API_TIMEOUT = Duration.ofSeconds(8);

    private final ObjectMapper json;
    private final LiveKitProperties properties;
    private final RoomServiceClient rooms;

    LiveKitMediaRoomAdapter(ObjectMapper json, LiveKitProperties properties) {
        this.json = json;
        this.properties = properties;
        // 关闭连接失败自动重试，避免非幂等创建请求在超时边界引发歧义
        OkHttpClient httpClient = new OkHttpClient.Builder()
                .callTimeout(ROOM_API_TIMEOUT)
                .retryOnConnectionFailure(false)
                .build();
        this.rooms = RoomServiceClient.createClient(
                properties.apiUrl().toString(), properties.apiKey(), properties.apiSecret(), () -> httpClient);
    }

    /**
     * 在 LiveKit 中创建房间，并将序列化后的通话话术写入房间 metadata 供语音 Agent 读取。
     */
    @Override
    public void createRoom(CallSession session) {
        String metadata;
        try {
            metadata = json.writeValueAsString(session.script());
        } catch (JsonProcessingException failure) {
            throw new IllegalStateException("Could not serialize the call script", failure);
        }

        LivekitModels.Room room = execute(
                rooms.createRoom(session.roomName(), EMPTY_ROOM_TIMEOUT_SECONDS, null, null, metadata),
                "create", session.roomName());
        // 核对服务端返回的房间名与元数据，确保房间按预期话术创建成功
        if (room == null || !session.roomName().equals(room.getName()) || !metadata.equals(room.getMetadata())) {
            throw new Unavailable("LiveKit did not confirm the requested room and metadata for " + session.roomName());
        }
    }

    /**
     * 为主叫方签发具备入房、发布音视频、订阅以及发布数据通道权限的短期 JWT 令牌。
     */
    @Override
    public Connection issueCallerToken(CallSession session) {
        AccessToken token = new AccessToken(properties.apiKey(), properties.apiSecret());
        token.setIdentity(session.callerIdentity());
        token.setTtl(JOIN_TOKEN_TTL.toMillis());
        token.addGrants(new RoomJoin(true), new RoomName(session.roomName()),
                new CanPublish(true), new CanSubscribe(true), new CanPublishData(true));
        return new Connection(token.toJwt(), properties.wsUrl().toString());
    }

    /**
     * 调用 LiveKit API 删除指定房间。
     */
    @Override
    public void deleteRoom(String roomName) {
        execute(rooms.deleteRoom(roomName), "delete", roomName);
    }

    /**
     * 同步执行 Retrofit 请求，并将非 2xx 响应或网络异常统一转换为 {@link Unavailable}。
     */
    private <T> T execute(Call<T> call, String operation, String roomName) {
        try {
            Response<T> response = call.execute();
            if (!response.isSuccessful()) {
                if (response.errorBody() != null) {
                    response.errorBody().close();
                }
                throw new Unavailable("LiveKit could not " + operation + " room " + roomName
                        + " (HTTP " + response.code() + ")");
            }
            return response.body();
        } catch (IOException failure) {
            throw new Unavailable("LiveKit " + operation + " request failed for room " + roomName, failure);
        }
    }
}
