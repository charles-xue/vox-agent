package callcontrol.infrastructure;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

/**
 * 通话记录数据库实体，对应 {@code call_record} 表中的单行数据。
 */
@TableName("call_record")
public class CallRecordRow {

    /** 自增主键 ID */
    @TableId(type = IdType.AUTO)
    private Long id;
    /** 媒体房间名称 */
    private final String roomName;
    /** 系统提示词 */
    private final String systemPrompt;
    /** 开场白 */
    private final String greeting;
    /** 可选的合成音色标识 */
    private final String voice;

    public CallRecordRow(String roomName, String systemPrompt, String greeting, String voice) {
        this.roomName = roomName;
        this.systemPrompt = systemPrompt;
        this.greeting = greeting;
        this.voice = voice;
    }

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public String getRoomName() {
        return roomName;
    }

    public String getSystemPrompt() {
        return systemPrompt;
    }

    public String getGreeting() {
        return greeting;
    }

    public String getVoice() {
        return voice;
    }
}
