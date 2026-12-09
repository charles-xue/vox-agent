package callcontrol.domain;

import java.nio.charset.StandardCharsets;

/**
 * 通话话术值对象，封装智能语音助手的系统提示词、开场白与可选音色配置。
 *
 * @param systemPrompt 系统提示词（为空白时自动使用默认提示词，UTF-8 编码不超过 65535 字节）
 * @param greeting     开场白（为空白时自动使用默认开场白，不超过 500 个 Unicode 字符）
 * @param voice        可选的合成音色标识（为空白时归一化为 {@code null}，不超过 128 个 Unicode 字符）
 */
public record CallScript(String systemPrompt, String greeting, String voice) {

    /** 默认系统提示词 */
    private static final String DEFAULT_SYSTEM_PROMPT = "你是一名礼貌高效的智能外呼客服，请用简洁自然的口语与用户交流。";
    /** 默认开场白 */
    private static final String DEFAULT_GREETING = "您好，我是智能语音助手，请问现在方便通话吗？";
    /** 系统提示词最大字节数，对应 MySQL TEXT 字段上限 */
    private static final int MAX_SYSTEM_PROMPT_BYTES = 65_535;
    /** 开场白最大字符数，对应 MySQL VARCHAR(500) 上限 */
    private static final int MAX_GREETING_CHARACTERS = 500;
    /** 音色标识最大字符数，对应 MySQL VARCHAR(128) 上限 */
    private static final int MAX_VOICE_CHARACTERS = 128;

    /**
     * 使用默认音色（{@code null}）构造通话话术。
     *
     * @param systemPrompt 系统提示词
     * @param greeting     开场白
     */
    public CallScript(String systemPrompt, String greeting) {
        this(systemPrompt, greeting, null);
    }

    /**
     * 紧凑构造方法：填充默认值、规范化音色字段，并按数据库存储约束校验各字段长度。
     */
    public CallScript {
        systemPrompt = useDefaultIfBlank(systemPrompt, DEFAULT_SYSTEM_PROMPT);
        greeting = useDefaultIfBlank(greeting, DEFAULT_GREETING);
        voice = trimOrNull(voice);

        // systemPrompt 按 UTF-8 字节长度校验，匹配数据库 TEXT 列限制
        if (systemPrompt.getBytes(StandardCharsets.UTF_8).length > MAX_SYSTEM_PROMPT_BYTES) {
            throw new IllegalArgumentException("systemPrompt must be at most 65535 UTF-8 bytes");
        }
        // greeting 与 voice 按 Unicode 码点数校验，兼容 Emoji 等代理对字符并匹配 VARCHAR 字符数限制
        if (greeting.codePointCount(0, greeting.length()) > MAX_GREETING_CHARACTERS) {
            throw new IllegalArgumentException("greeting must be at most 500 characters");
        }
        if (voice != null && voice.codePointCount(0, voice.length()) > MAX_VOICE_CHARACTERS) {
            throw new IllegalArgumentException("voice must be at most 128 characters");
        }
    }

    /**
     * 若输入文本为 {@code null} 或仅包含空白字符，则返回默认文本；否则保留原文本。
     */
    private static String useDefaultIfBlank(String text, String defaultText) {
        return text == null || text.isBlank() ? defaultText : text;
    }

    /**
     * 若输入文本为 {@code null} 或仅包含空白字符，则返回 {@code null}；否则去除首尾空白。
     */
    private static String trimOrNull(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        return text.strip();
    }
}
