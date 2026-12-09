package callcontrol.interfaces;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import callcontrol.application.StartCallService;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

/**
 * {@link CallController} MockMvc 单元测试，验证接口入参解析、响应头及非法类型拦截逻辑。
 */
class CallControllerTest {

    private final StartCallService startCall = mock(StartCallService.class);
    private final MockMvc mvc = MockMvcBuilders.standaloneSetup(new CallController(startCall)).build();

    /** 验证无请求体且无 Content-Type 的 POST 请求可正常发起通话，并返回 no-store 响应头与连接凭证。 */
    @Test
    void acceptsPostWithoutBodyOrContentType() throws Exception {
        when(startCall.start(null, null, null))
                .thenReturn(new StartCallService.StartedCall("call-example", "jwt", "ws://127.0.0.1:7880"));

        mvc.perform(post("/api/calls/start"))
                .andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.roomName").value("call-example"))
                .andExpect(jsonPath("$.token").value("jwt"))
                .andExpect(jsonPath("$.livekitUrl").value("ws://127.0.0.1:7880"));
    }

    /** 验证请求体中的自定义 voice 字段会被正确透传给应用服务。 */
    @Test
    void forwardsCustomVoiceToStartCallService() throws Exception {
        when(startCall.start(null, null, "longyingmu_v3"))
                .thenReturn(new StartCallService.StartedCall("call-voice", "jwt", "ws://127.0.0.1:7880"));

        mvc.perform(post("/api/calls/start")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"voice\":\"longyingmu_v3\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.roomName").value("call-voice"));
    }

    /** 验证请求体中出现数字或布尔值等非字符串话术字段时，直接返回 HTTP 400 且不调用应用服务。 */
    @Test
    void rejectsNonStringScriptFieldsBeforeStartingACall() throws Exception {
        mvc.perform(post("/api/calls/start").contentType(MediaType.APPLICATION_JSON).content("{\"greeting\":42}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.detail").value("greeting must be a string"));

        mvc.perform(post("/api/calls/start").contentType(MediaType.APPLICATION_JSON).content("{\"voice\":true}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.detail").value("voice must be a string"));

        verifyNoInteractions(startCall);
    }
}
