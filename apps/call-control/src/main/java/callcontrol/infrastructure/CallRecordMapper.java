package callcontrol.infrastructure;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Mapper;

/**
 * 通话记录表（{@code call_record}）的 MyBatis-Plus 持久层 Mapper 接口。
 */
@Mapper
interface CallRecordMapper extends BaseMapper<CallRecordRow> {}
