package callcontrol.infrastructure;

import java.net.URI;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * LiveKit 服务配置属性，绑定 {@code livekit.*} 配置项并在启动阶段完成合法性校验。
 *
 * @param apiUrl    LiveKit 服务端 HTTP/HTTPS 管理 API 地址
 * @param wsUrl     供客户端连接的 LiveKit WebSocket（ws/wss）地址
 * @param apiKey    LiveKit API Key
 * @param apiSecret LiveKit API Secret
 */
@ConfigurationProperties("livekit")
public record LiveKitProperties(URI apiUrl, URI wsUrl, String apiKey, String apiSecret) {

    /**
     * 紧凑构造方法：校验 URL 协议与格式，并确保 API 密钥非空。
     */
    public LiveKitProperties {
        validateUrl(apiUrl, "livekit.api-url", "http", "https");
        validateUrl(wsUrl, "livekit.ws-url", "ws", "wss");
        if (apiKey == null || apiKey.isBlank() || apiSecret == null || apiSecret.isBlank()) {
            throw new IllegalArgumentException("LiveKit API key and secret must be configured");
        }
    }

    /**
     * 校验指定配置项为合法的绝对 URL（包含主机名、不含内嵌用户信息，且协议匹配允许列表）。
     */
    private static void validateUrl(URI url, String property, String scheme, String secureScheme) {
        if (url == null || url.getHost() == null || url.getUserInfo() != null
                || !(scheme.equalsIgnoreCase(url.getScheme()) || secureScheme.equalsIgnoreCase(url.getScheme()))) {
            throw new IllegalArgumentException(property + " must be an absolute " + scheme + " or " + secureScheme + " URL");
        }
    }
}
