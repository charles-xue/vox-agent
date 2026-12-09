package callcontrol.domain;

/**
 * 通话会话领域对象，表示一次外呼/语音通话的房间与主叫方信息。
 *
 * @param roomName       媒体房间名称（格式为 {@code call-<id>}）
 * @param callerIdentity 主叫方在媒体房间中的身份标识（格式为 {@code caller-<id>}）
 * @param script         本次通话使用的话术配置
 */
public record CallSession(String roomName, String callerIdentity, CallScript script) {

    /**
     * 基于通话话术与全局唯一标识创建新的通话会话。
     *
     * @param script     通话话术
     * @param identifier 全局唯一会话 ID（通常由雪花算法生成）
     * @return 新创建的通话会话
     */
    public static CallSession create(CallScript script, long identifier) {
        return new CallSession("call-" + identifier, "caller-" + identifier, script);
    }
}
