package callcontrol.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;
import static org.assertj.core.api.Assertions.assertThatIllegalStateException;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;

/**
 * {@link SnowflakeIdGenerator} 单元测试，覆盖位段编码、序列号耗尽等待、时钟回拨检测、并发唯一性及节点 ID 校验。
 */
class SnowflakeIdGeneratorTest {

    /** 固定测试时间点（距离纪元起点恰好 1 毫秒） */
    private static final Instant TEST_TIME = Instant.parse("2025-01-01T00:00:00.001Z");

    /** 验证时间戳、工作节点 ID 与序列号分别编码在互不重叠的位段中。 */
    @Test
    void encodesTimestampWorkerAndSequenceInSeparateBits() {
        Clock clock = Clock.fixed(TEST_TIME, ZoneOffset.UTC);
        SnowflakeIdGenerator first = new SnowflakeIdGenerator(0, clock);
        SnowflakeIdGenerator second = new SnowflakeIdGenerator(1023, clock);

        assertThat(first.nextId()).isEqualTo(1L << 22);
        assertThat(first.nextId()).isEqualTo((1L << 22) + 1);
        assertThat(second.nextId()).isEqualTo((1L << 22) | (1023L << 12));
    }

    /** 验证同一毫秒内 4096 个序列号用尽后，生成器会等待至下一毫秒并重置序列号为 0。 */
    @Test
    void waitsForTheNextMillisecondWhenTheSequenceIsExhausted() {
        Clock clock = mock(Clock.class);
        long timestamp = TEST_TIME.toEpochMilli();
        when(clock.millis()).thenReturn(timestamp);
        SnowflakeIdGenerator generator = new SnowflakeIdGenerator(0, clock);

        for (int sequence = 0; sequence < 4096; sequence++) {
            assertThat(generator.nextId()).isEqualTo((1L << 22) + sequence);
        }
        when(clock.millis()).thenReturn(timestamp, timestamp + 1);

        assertThat(generator.nextId()).isEqualTo(2L << 22);
    }

    /** 验证检测到时钟回拨时抛出异常，且时钟恢复后序列号能够正确延续不重复。 */
    @Test
    void rejectsClockRollbackAndKeepsTheSequenceWhenTheClockRecovers() {
        Clock clock = mock(Clock.class);
        long timestamp = TEST_TIME.toEpochMilli();
        when(clock.millis()).thenReturn(timestamp, timestamp - 1, timestamp);
        SnowflakeIdGenerator generator = new SnowflakeIdGenerator(0, clock);

        long firstId = generator.nextId();
        assertThatIllegalStateException().isThrownBy(generator::nextId).withMessageContaining("backwards");
        assertThat(generator.nextId()).isEqualTo(firstId + 1);
    }

    /** 验证多线程在同一毫秒内并发调用时生成的所有 ID 均唯一。 */
    @Test
    void generatesUniqueIdsForConcurrentCallsInTheSameMillisecond() {
        SnowflakeIdGenerator generator = new SnowflakeIdGenerator(0, Clock.fixed(TEST_TIME, ZoneOffset.UTC));

        long[] ids = IntStream.range(0, 2048).parallel().mapToLong(request -> generator.nextId()).toArray();

        assertThat(ids).doesNotHaveDuplicates();
    }

    /** 验证超出 0 ~ 1023 范围的非法工作节点 ID 会被构造方法拒绝。 */
    @Test
    void rejectsInvalidWorkerIds() {
        assertThatIllegalArgumentException().isThrownBy(() -> new SnowflakeIdGenerator(-1));
        assertThatIllegalArgumentException().isThrownBy(() -> new SnowflakeIdGenerator(1024));
    }
}
