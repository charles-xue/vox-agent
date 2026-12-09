package callcontrol.infrastructure;

import callcontrol.application.CallRecordRepository;
import callcontrol.domain.CallSession;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Repository;

/**
 * 基于 MyBatis-Plus 的通话记录仓储实现，将领域对象 {@link CallSession} 映射并持久化到数据库。
 */
@Repository
class MyBatisCallRecordRepository implements CallRecordRepository {

    private final CallRecordMapper mapper;

    MyBatisCallRecordRepository(CallRecordMapper mapper) {
        this.mapper = mapper;
    }

    /**
     * 插入一条通话记录；当受影响行数不为 1 或触发数据完整性约束冲突时，抛出 {@link InsertRejected}。
     */
    @Override
    public void save(CallSession session) {
        CallRecordRow row = new CallRecordRow(session.roomName(), session.script().systemPrompt(),
            session.script().greeting(), session.script().voice());
        try {
            if (mapper.insert(row) != 1) {
                throw new InsertRejected(null);
            }
        } catch (DataIntegrityViolationException failure) {
            // 仅将明确的数据约束拒绝转换为 InsertRejected，连接中断等其他异常直接向上抛出
            throw new InsertRejected(failure);
        }
    }
}
