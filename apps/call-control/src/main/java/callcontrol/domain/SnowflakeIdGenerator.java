package callcontrol.domain;

import java.time.Clock;
import java.time.Instant;

/**
 * 基于雪花算法（Snowflake）的线程安全分布式 64 位唯一 ID 生成器。
 * <p>
 * 位布局（高位到低位）：1 位符号位（恒为 0） + 41 位相对时间戳（毫秒） + 10 位工作节点 ID + 12 位毫秒内序列号。
 */
public final class SnowflakeIdGenerator {

    /** 自定义纪元起点（2025-01-01T00:00:00Z 对应的毫秒时间戳） */
    private static final long EPOCH_MILLIS = Instant.parse("2025-01-01T00:00:00Z").toEpochMilli();
    /** 工作节点 ID 所占位数（支持 0 ~ 1023） */
    private static final int WORKER_BITS = 10;
    /** 同一毫秒内自增序列号所占位数（支持 0 ~ 4095） */
    private static final int SEQUENCE_BITS = 12;
    /** 允许的最大工作节点 ID */
    private static final int MAX_WORKER_ID = (1 << WORKER_BITS) - 1;
    /** 单毫秒内允许的最大序列号 */
    private static final int MAX_SEQUENCE = (1 << SEQUENCE_BITS) - 1;
    /** 41 位相对时间戳上限 */
    private static final long MAX_TIMESTAMP = (1L << 41) - 1;

    private final int workerId;
    private final Clock clock;
    /** 上一次成功生成 ID 时的相对毫秒时间戳 */
    private long lastTimestamp = -1;
    /** 当前毫秒内已分配的序列号 */
    private int sequence;

    /**
     * 使用系统 UTC 时钟构造雪花 ID 生成器。
     *
     * @param workerId 工作节点 ID，取值范围为 0 ~ 1023
     */
    public SnowflakeIdGenerator(int workerId) {
        this(workerId, Clock.systemUTC());
    }

    /**
     * 使用指定时钟构造雪花 ID 生成器（便于单元测试注入可控时钟）。
     *
     * @param workerId 工作节点 ID，取值范围为 0 ~ 1023
     * @param clock    时间源
     */
    SnowflakeIdGenerator(int workerId, Clock clock) {
        if (workerId < 0 || workerId > MAX_WORKER_ID) {
            throw new IllegalArgumentException("Snowflake worker ID must be between 0 and " + MAX_WORKER_ID);
        }
        this.workerId = workerId;
        this.clock = clock;
    }

    /**
     * 生成下一个单调递增的唯一 ID。
     * 若当前毫秒内序列号已耗尽，则自旋等待至下一毫秒。
     *
     * @return 64 位正整数唯一 ID
     */
    public synchronized long nextId() {
        long timestamp = currentTimestamp();
        // 同一毫秒内序列号达到上限时，自旋等待时钟推进到下一毫秒
        if (timestamp == lastTimestamp && sequence == MAX_SEQUENCE) {
            do {
                Thread.onSpinWait();
                timestamp = currentTimestamp();
            } while (timestamp == lastTimestamp);
        }

        // 同一毫秒内序列号递增，进入新毫秒则归零
        sequence = timestamp == lastTimestamp ? sequence + 1 : 0;
        lastTimestamp = timestamp;
        return (timestamp << (WORKER_BITS + SEQUENCE_BITS)) | ((long) workerId << SEQUENCE_BITS) | sequence;
    }

    /**
     * 获取相对于纪元起点的当前毫秒时间戳，并校验时间范围与时钟回拨。
     */
    private long currentTimestamp() {
        long timestamp = clock.millis() - EPOCH_MILLIS;
        if (timestamp < 0 || timestamp > MAX_TIMESTAMP) {
            throw new IllegalStateException("Clock is outside the Snowflake timestamp range");
        }
        if (timestamp < lastTimestamp) {
            throw new IllegalStateException("Clock moved backwards while generating a Snowflake ID");
        }
        return timestamp;
    }
}
