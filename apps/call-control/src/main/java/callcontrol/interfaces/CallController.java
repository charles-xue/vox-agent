package callcontrol.interfaces;

import com.fasterxml.jackson.databind.JsonNode;
import callcontrol.application.MediaRoomPort;
import callcontrol.application.StartCallService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/**
 * 通话控制 REST API 控制器，对外暴露发起语音通话接口及统一错误响应转换。
 */
@RestController
class CallController {

    private static final Logger log = LoggerFactory.getLogger(CallController.class);

    private final StartCallService startCall;

    CallController(StartCallService startCall) {
        this.startCall = startCall;
    }

    /**
     * 发起一次新通话，支持空请求体（全部使用默认配置）或自定义提示词、开场白与音色。
     * 响应中携带敏感访问令牌，因此强制设置 {@code Cache-Control: no-store} 禁止缓存。
     *
     * @param request 可选的发起通话请求体
     * @return 包含房间名、JWT 令牌与 LiveKit WebSocket 地址的响应
     */
    @PostMapping("/api/calls/start")
    ResponseEntity<StartCallResponse> start(@RequestBody(required = false) StartCallRequest request) {
        StartCallService.StartedCall call;
        if (request == null) {
            call = startCall.start(null, null, null);
        } else {
            call = startCall.start(
                    textOrNull(request.systemPrompt(), "systemPrompt"),
                    textOrNull(request.greeting(), "greeting"),
                    textOrNull(request.voice(), "voice"));
        }
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(new StartCallResponse(call.roomName(), call.token(), call.livekitUrl()));
    }

    /**
     * 处理请求字段类型非法或话术校验失败异常，返回 HTTP 400 ProblemDetail。
     */
    @ExceptionHandler({StartCallService.InvalidScript.class, InvalidRequest.class})
    ProblemDetail invalidScript(RuntimeException failure) {
        return ProblemDetail.forStatusAndDetail(HttpStatus.BAD_REQUEST, failure.getMessage());
    }

    /**
     * 处理下游媒体房间服务不可用异常，记录告警并返回 HTTP 502 ProblemDetail。
     */
    @ExceptionHandler(MediaRoomPort.Unavailable.class)
    ProblemDetail roomUnavailable(MediaRoomPort.Unavailable failure) {
        log.warn("{}", failure.getMessage());
        return ProblemDetail.forStatusAndDetail(HttpStatus.BAD_GATEWAY, "Could not create the media room");
    }

    /**
     * 将可选 JSON 字段严格解析为字符串或 {@code null}，拒绝数字、布尔值等非字符串隐式强转。
     */
    private static String textOrNull(JsonNode value, String field) {
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isTextual()) {
            throw new InvalidRequest(field + " must be a string");
        }
        return value.textValue();
    }

    /**
     * 发起通话接口请求体；使用 {@link JsonNode} 接收字段以便严格校验 JSON 类型。
     */
    record StartCallRequest(JsonNode systemPrompt, JsonNode greeting, JsonNode voice) {}

    /**
     * 发起通话接口响应体。
     *
     * @param roomName   媒体房间名称
     * @param token      主叫方入房 JWT 令牌
     * @param livekitUrl LiveKit WebSocket 连接地址
     */
    record StartCallResponse(String roomName, String token, String livekitUrl) {}

    /**
     * 请求参数 JSON 类型不合法时抛出的内部异常。
     */
    private static class InvalidRequest extends RuntimeException {
        InvalidRequest(String message) {
            super(message);
        }
    }
}
