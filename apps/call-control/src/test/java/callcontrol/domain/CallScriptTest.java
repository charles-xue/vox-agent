package callcontrol.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;

/**
 * {@link CallScript} 单元测试，验证默认值填充、数据库存储口径长度校验及可选音色规范化。
 */
class CallScriptTest {

    /** 验证系统提示词与开场白在为 null 或空白字符串时各自独立回退到默认值。 */
    @Test
    void fillsMissingAndBlankFieldsIndependently() {
        CallScript defaultScript = new CallScript(null, null);

        assertThat(defaultScript).isEqualTo(new CallScript("你是一名礼貌高效的智能外呼客服，请用简洁自然的口语与用户交流。",
                "您好，我是智能语音助手，请问现在方便通话吗？"));
        assertThat(new CallScript(" \t\n", "您好 👋"))
                .isEqualTo(new CallScript(defaultScript.systemPrompt(), "您好 👋"));
        assertThat(new CallScript(" 测试话术 ", "\u3000"))
                .isEqualTo(new CallScript(" 测试话术 ", defaultScript.greeting()));
    }

    /** 验证长度上限与 MySQL 存储口径一致：提示词按 UTF-8 字节数计，开场白按 Unicode 码点数计。 */
    @Test
    void measuresLengthsInTheUnitsUsedByMySql() {
        // 21845 个中文字符（每个占 3 字节）恰好为 65535 字节
        String maxPrompt = "汉".repeat(21_845);
        // 500 个 Emoji（每个占 1 个码点、2 个 UTF-16 char）恰好为 500 字符
        String maxGreeting = "👋".repeat(500);

        assertThat(new CallScript(maxPrompt, maxGreeting).greeting()).isEqualTo(maxGreeting);
        assertThatIllegalArgumentException().isThrownBy(() -> new CallScript(maxPrompt + "a", null))
                .withMessageContaining("systemPrompt");
        assertThatIllegalArgumentException().isThrownBy(() -> new CallScript(null, maxGreeting + "a"))
                .withMessageContaining("greeting");
    }

    /** 验证可选音色字段的空白归一化、首尾去空白与 128 字符上限校验。 */
    @Test
    void normalizesAndValidatesOptionalVoice() {
        assertThat(new CallScript(null, null, "   ").voice()).isNull();
        assertThat(new CallScript(null, null, "  longyingmu_v3  ").voice()).isEqualTo("longyingmu_v3");
        assertThat(new CallScript(null, null, "v".repeat(128)).voice()).hasSize(128);
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new CallScript(null, null, "v".repeat(129)))
                .withMessageContaining("voice");
    }
}
