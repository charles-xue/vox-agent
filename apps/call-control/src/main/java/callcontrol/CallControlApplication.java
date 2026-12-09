package callcontrol;

import callcontrol.application.CallRecordRepository;
import callcontrol.application.MediaRoomPort;
import callcontrol.application.StartCallService;
import callcontrol.domain.SnowflakeIdGenerator;
import callcontrol.infrastructure.LiveKitProperties;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;

/**
 * 呼叫控制服务启动类，负责 Spring Boot 应用引导与核心应用服务 Bean 装配。
 */
@SpringBootApplication
@EnableConfigurationProperties(LiveKitProperties.class)
public class CallControlApplication {

    public static void main(String[] args) {
        SpringApplication.run(CallControlApplication.class, args);
    }

    /**
     * 装配发起通话应用服务，并按配置的工作节点 ID 初始化雪花 ID 生成器。
     *
     * @param mediaRooms 媒体房间端口实现
     * @param records    通话记录仓储实现
     * @param workerId   雪花算法工作节点 ID（来自配置 call-control.snowflake.worker-id）
     * @return 发起通话应用服务实例
     */
    @Bean
    StartCallService startCallService(MediaRoomPort mediaRooms, CallRecordRepository records,
                                      @Value("${call-control.snowflake.worker-id}") int workerId) {
        return new StartCallService(mediaRooms, records, new SnowflakeIdGenerator(workerId));
    }
}
