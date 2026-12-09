package callcontrol.application;

import callcontrol.domain.CallSession;

/**
 * 媒体房间端口接口，抽象底层实时音视频服务（如 LiveKit）的房间管理与令牌签发能力。
 */
public interface MediaRoomPort {

    /**
     * 在媒体服务中创建房间，并写入通话话术元数据。
     *
     * @param session 通话会话信息
     * @throws Unavailable 当媒体服务不可用或未确认房间创建成功时抛出
     */
    void createRoom(CallSession session);

    /**
     * 为主叫方签发加入媒体房间所需的访问令牌与连接地址。
     *
     * @param session 通话会话信息
     * @return 包含访问令牌与 WebSocket 地址的连接凭证
     */
    Connection issueCallerToken(CallSession session);

    /**
     * 删除指定的媒体房间，用于流程失败时的补偿清理。
     *
     * @param roomName 房间名称
     * @throws Unavailable 当删除请求失败时抛出
     */
    void deleteRoom(String roomName);

    /**
     * 客户端连接媒体房间所需的凭证信息。
     *
     * @param token      加入房间使用的 JWT 访问令牌
     * @param livekitUrl 媒体服务的 WebSocket 连接地址
     */
    record Connection(String token, String livekitUrl) {}

    /**
     * 媒体房间服务不可用或上游调用失败时抛出的异常。
     */
    class Unavailable extends RuntimeException {
        public Unavailable(String message) {
            super(message);
        }

        public Unavailable(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
