package callcontrol.interfaces;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/**
 * Web MVC 跨域配置，允许本地前端开发服务器（Vite 默认端口 5173）调用发起通话接口。
 */
@Configuration(proxyBeanMethods = false)
class WebCorsConfig implements WebMvcConfigurer {

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/api/calls/start")
                .allowedOrigins("http://127.0.0.1:5173", "http://localhost:5173")
                .allowedMethods("POST")
                .allowedHeaders("Content-Type");
    }
}
