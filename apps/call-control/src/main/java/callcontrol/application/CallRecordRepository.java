package callcontrol.application;

import callcontrol.domain.CallSession;

/**
 * 通话记录仓储端口接口，负责持久化通话会话记录。
 */
public interface CallRecordRepository {

    /**
     * 保存一条新的通话会话记录。
     *
     * @param session 待保存的通话会话
     * @throws InsertRejected 当数据库明确拒绝插入且未保存任何记录时抛出
     */
    void save(CallSession session);

    /**
     * 表示数据库明确拒绝了插入请求且未写入记录的异常。
     * 调用方可据此安全地执行补偿清理（例如删除已创建的媒体房间）。
     */
    class InsertRejected extends RuntimeException {
        public InsertRejected(Throwable cause) {
            super("The database rejected the call record", cause);
        }
    }
}
