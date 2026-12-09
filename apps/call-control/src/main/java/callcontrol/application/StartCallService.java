package callcontrol.application;

import callcontrol.domain.CallScript;
import callcontrol.domain.CallSession;
import callcontrol.domain.SnowflakeIdGenerator;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * 发起通话应用服务，负责编排话术校验、会话创建、媒体房间创建、令牌签发、记录落库及异常补偿逻辑。
 */
public class StartCallService {

    private static final Logger log = LoggerFactory.getLogger(StartCallService.class);

    private final MediaRoomPort mediaRooms;
    private final CallRecordRepository records;
    private final SnowflakeIdGenerator sessionIds;

    public StartCallService(MediaRoomPort mediaRooms, CallRecordRepository records, SnowflakeIdGenerator sessionIds) {
        this.mediaRooms = mediaRooms;
        this.records = records;
        this.sessionIds = sessionIds;
    }

    /**
     * 使用默认音色发起一次新通话。
     *
     * @param systemPrompt 系统提示词（可为空）
     * @param greeting     开场白（可为空）
     * @return 已启动通话的房间名称与连接凭证
     */
    public StartedCall start(String systemPrompt, String greeting) {
        return start(systemPrompt, greeting, null);
    }

    /**
     * 发起一次新通话。
     * 执行顺序：校验并构造话术 -> 创建媒体房间 -> 签发主叫令牌 -> 持久化通话记录。
     * 若令牌签发失败或数据库明确拒绝写入，则立即删除已创建的媒体房间；
     * 若数据库异常导致写入结果未知，则保留房间等待其自动过期。
     *
     * @param systemPrompt 系统提示词（可为空）
     * @param greeting     开场白（可为空）
     * @param voice        可选的合成音色标识（可为空）
     * @return 已启动通话的房间名称与连接凭证
     * @throws InvalidScript 当话术参数不符合长度或格式要求时抛出
     */
    public StartedCall start(String systemPrompt, String greeting, String voice) {
        CallScript script;
        try {
            script = new CallScript(systemPrompt, greeting, voice);
        } catch (IllegalArgumentException failure) {
            throw new InvalidScript(failure);
        }

        CallSession session = CallSession.create(script, sessionIds.nextId());
        mediaRooms.createRoom(session);

        MediaRoomPort.Connection connection;
        try {
            connection = mediaRooms.issueCallerToken(session);
        } catch (RuntimeException failure) {
            // 房间已创建成功但令牌签发失败，立即补偿删除房间
            discardRoom(session.roomName(), failure);
            throw failure;
        }

        try {
            records.save(session);
        } catch (CallRecordRepository.InsertRejected failure) {
            // 数据库明确拒绝写入，可安全补偿删除已创建的房间
            discardRoom(session.roomName(), failure);
            throw failure;
        } catch (RuntimeException failure) {
            // 数据库连接中断等未知异常可能导致记录实际已落库，此处不删除房间，交由媒体服务超时回收
            log.warn("Call record outcome unknown for {}; leaving the room to expire", session.roomName());
            throw failure;
        }
        return new StartedCall(session.roomName(), connection.token(), connection.livekitUrl());
    }

    /**
     * 尽力删除已创建的媒体房间；若清理本身失败，将清理异常挂载到原异常的 suppressed 列表中。
     */
    private void discardRoom(String roomName, RuntimeException failure) {
        try {
            mediaRooms.deleteRoom(roomName);
        } catch (RuntimeException cleanupFailure) {
            failure.addSuppressed(cleanupFailure);
            log.warn("Could not delete room {}; leaving it to expire", roomName);
        }
    }

    /**
     * 发起通话成功的返回结果。
     *
     * @param roomName   媒体房间名称
     * @param token      主叫方加入房间的访问令牌
     * @param livekitUrl 媒体服务 WebSocket 地址
     */
    public record StartedCall(String roomName, String token, String livekitUrl) {}

    /**
     * 话术参数校验失败时抛出的应用层异常。
     */
    public static class InvalidScript extends RuntimeException {
        InvalidScript(IllegalArgumentException cause) {
            super(cause.getMessage(), cause);
        }
    }
}
