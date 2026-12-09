package callcontrol.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.inOrder;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import callcontrol.domain.CallScript;
import callcontrol.domain.CallSession;
import callcontrol.domain.SnowflakeIdGenerator;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.InOrder;

/**
 * {@link StartCallService} 单元测试，覆盖正常发起通话流程及各阶段失败时的补偿清理策略。
 */
class StartCallServiceTest {

    private final MediaRoomPort mediaRooms = mock(MediaRoomPort.class);
    private final CallRecordRepository records = mock(CallRecordRepository.class);
    private final StartCallService service = new StartCallService(mediaRooms, records, new SnowflakeIdGenerator(0));

    /** 验证正常流程严格按照“创建房间 -> 签发令牌 -> 持久化记录”顺序执行，且全程复用同一会话对象。 */
    @Test
    void createsRoomAndTokenBeforeSavingTheSameSession() {
        when(mediaRooms.issueCallerToken(any())).thenReturn(new MediaRoomPort.Connection("jwt", "ws://localhost:7880"));

        StartCallService.StartedCall result = service.start("测试提示词", "您好", "longyingmu_v3");

        InOrder order = inOrder(mediaRooms, records);
        ArgumentCaptor<CallSession> created = ArgumentCaptor.forClass(CallSession.class);
        order.verify(mediaRooms).createRoom(created.capture());
        CallSession session = created.getValue();
        order.verify(mediaRooms).issueCallerToken(session);
        order.verify(records).save(session);
        assertThat(session.roomName()).matches("call-[0-9]+");
        assertThat(session.callerIdentity()).isEqualTo("caller-" + session.roomName().substring("call-".length()));
        assertThat(session.script()).isEqualTo(new CallScript("测试提示词", "您好", "longyingmu_v3"));
        assertThat(result).isEqualTo(new StartCallService.StartedCall(session.roomName(), "jwt", "ws://localhost:7880"));
    }

    /** 验证非法话术在校验阶段即被拒绝，不会触发创建房间或写入数据库等副作用。 */
    @Test
    void rejectsInvalidScriptBeforeCreatingAnySideEffects() {
        assertThatThrownBy(() -> service.start(null, "a".repeat(501)))
                .isInstanceOf(StartCallService.InvalidScript.class);

        verifyNoInteractions(mediaRooms, records);
    }

    /** 验证创建房间未确认（如超时）时，直接失败而不签发令牌、不落库，也不尝试删除房间。 */
    @Test
    void skipsPersistenceAndCleanupWhenRoomCreationIsUnconfirmed() {
        MediaRoomPort.Unavailable outage = new MediaRoomPort.Unavailable("Create room timed out");
        doThrow(outage).when(mediaRooms).createRoom(any());

        assertThatThrownBy(() -> service.start(null, null)).isSameAs(outage);

        verifyNoInteractions(records);
        verify(mediaRooms, never()).issueCallerToken(any());
        verify(mediaRooms, never()).deleteRoom(any());
    }

    /** 验证房间已创建但令牌签发失败时，立即删除已创建的房间且不写库。 */
    @Test
    void deletesConfirmedRoomIfTokenSigningFails() {
        IllegalStateException failure = new IllegalStateException("Could not sign token");
        when(mediaRooms.issueCallerToken(any())).thenThrow(failure);

        assertThatThrownBy(() -> service.start(null, null)).isSameAs(failure);

        ArgumentCaptor<CallSession> created = ArgumentCaptor.forClass(CallSession.class);
        verify(mediaRooms).createRoom(created.capture());
        verify(mediaRooms).deleteRoom(created.getValue().roomName());
        verifyNoInteractions(records);
    }

    /** 验证数据库明确拒绝插入时，立即补偿删除已创建的房间。 */
    @Test
    void deletesConfirmedRoomWhenInsertIsRejected() {
        when(mediaRooms.issueCallerToken(any())).thenReturn(new MediaRoomPort.Connection("jwt", "ws://localhost:7880"));
        CallRecordRepository.InsertRejected rejection = new CallRecordRepository.InsertRejected(null);
        doThrow(rejection).when(records).save(any());

        assertThatThrownBy(() -> service.start(null, null)).isSameAs(rejection);

        ArgumentCaptor<CallSession> created = ArgumentCaptor.forClass(CallSession.class);
        verify(mediaRooms).createRoom(created.capture());
        verify(mediaRooms).deleteRoom(created.getValue().roomName());
    }

    /** 验证数据库发生连接中断等结果未知的异常时，保留房间等待自动过期而不主动删除。 */
    @Test
    void leavesRoomToExpireWhenInsertOutcomeIsUnknown() {
        when(mediaRooms.issueCallerToken(any())).thenReturn(new MediaRoomPort.Connection("jwt", "ws://localhost:7880"));
        IllegalStateException failure = new IllegalStateException("Database connection was interrupted");
        doThrow(failure).when(records).save(any());

        assertThatThrownBy(() -> service.start(null, null)).isSameAs(failure);

        verify(mediaRooms, never()).deleteRoom(any());
    }
}
