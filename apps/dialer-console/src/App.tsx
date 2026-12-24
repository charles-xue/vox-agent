import {
  Accordion,
  Alert,
  Badge,
  Button,
  Collapse,
  Group,
  Paper,
  ScrollArea,
  Stack,
  Text,
  TextInput,
  Textarea,
  Title,
} from '@mantine/core';
import { useReducedMotion } from '@mantine/hooks';
import { useEffect, useRef, useState } from 'react';
import { useCall } from './useCall';

const status = {
  idle: { label: '空闲', color: 'gray' },
  connecting: { label: '呼叫连接中', color: 'yellow' },
  inCall: { label: '通话中', color: 'teal' },
  ended: { label: '已挂断', color: 'gray' },
  error: { label: '呼叫失败', color: 'red' },
};

const dialLabels = { idle: '模拟外呼', ended: '重新呼叫', error: '重试' };

const VOICE_PRESETS = [
  { id: '', label: '默认音色', desc: '跟随服务端配置' },
  { id: 'longyingmu_v3', label: '龙应沐', desc: '知性客服女' },
  { id: 'longyingling_v3', label: '龙应聆', desc: '温和客服女' },
  { id: 'longyingtao_v3', label: '龙应桃', desc: '淡定客服女' },
  { id: 'longxiaochun_v3', label: '龙小淳', desc: '亲切女声' },
  { id: 'longxiaoxia_v3', label: '龙小夏', desc: '自然女声' },
  { id: 'longanhuan_v3', label: '龙安欢', desc: '元气女声' },
  { id: 'longanyang', label: '龙安洋', desc: '阳光男声' },
  { id: 'longshu_v3', label: '龙书', desc: '沉稳男声' },
] as const;

const VOICE_STORAGE_KEY = 'voxagent.customVoice';

function readSavedVoice(): string {
  try {
    return window.localStorage.getItem(VOICE_STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

function resolveVoiceSummary(voice: string): string {
  const trimmed = voice.trim();
  if (!trimmed) return '默认';
  const preset = VOICE_PRESETS.find((item) => item.id === trimmed);
  return preset ? `${preset.label} · ${preset.desc}` : trimmed;
}

function CallTimer({ startedAt }: { startedAt: number }) {
  const [now, setNow] = useState(startedAt);

  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, []);

  const elapsed = Math.max(0, Math.floor((now - startedAt) / 1000));
  const format = (value: number) => String(value).padStart(2, '0');
  return <time aria-label="通话时长">{format(Math.floor(elapsed / 60))}:{format(elapsed % 60)}</time>;
}

export function App() {
  const call = useCall();
  const [greeting, setGreeting] = useState('');
  const [systemPrompt, setSystemPrompt] = useState('');
  const [voice, setVoice] = useState<string>(readSavedVoice);
  const [voicePanelOpen, setVoicePanelOpen] = useState(false);
  const [openSettings, setOpenSettings] = useState<string | null>(null);
  const transcriptLog = useRef<HTMLDivElement>(null);
  const { phase, transcripts } = call;
  const active = phase === 'connecting' || phase === 'inCall';
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    try {
      if (voice.trim()) {
        window.localStorage.setItem(VOICE_STORAGE_KEY, voice.trim());
      } else {
        window.localStorage.removeItem(VOICE_STORAGE_KEY);
      }
    } catch {
      // 忽略超出存储配额或隐私模式导致的错误。
    }
  }, [voice]);

  useEffect(() => {
    const log = transcriptLog.current;
    if (log && transcripts.size) {
      log.scrollTo({ top: log.scrollHeight, behavior: reduceMotion ? 'instant' : 'smooth' });
    }
  }, [transcripts, reduceMotion]);

  return (
    <main className="console">
      <header>
        <Text size="sm" c="teal.9" fw={700}>VoxAgent</Text>
        <Title order={1} className="page-title">拨号与字幕控制台</Title>
      </header>

      <div className="workspace">
        <Paper component="section" withBorder radius="lg" p="lg" aria-labelledby="call-title">
          <Stack gap="md">
            <Group justify="space-between" gap="xs">
              <Title order={2} id="call-title" size="h4">通话控制</Title>
              <Group gap="xs" className="timer">
                <Badge role="status" color={status[phase].color} variant="dot">{status[phase].label}</Badge>
                {phase === 'inCall' && <CallTimer key={call.startedAt} startedAt={call.startedAt} />}
              </Group>
            </Group>
            <Group grow wrap="nowrap" gap="xs">
              {active ? (
                <>
                  <Button size="md" variant="default" disabled={phase !== 'inCall' || call.changingMute} onClick={call.toggleMute}>
                    {call.muted ? '取消静音' : '静音'}
                  </Button>
                  <Button size="md" color="red" variant="light" onClick={call.hangUp}>挂断</Button>
                </>
              ) : (
                <Button size="md" onClick={() => {
                  setOpenSettings(null);
                  setVoicePanelOpen(false);
                  void call.start({ greeting, systemPrompt, voice });
                }}>
                  {dialLabels[phase]}
                </Button>
              )}
            </Group>

            <Button
              variant={voice.trim() ? 'light' : 'default'}
              color={voice.trim() ? 'teal' : 'gray'}
              size="sm"
              fullWidth
              disabled={active}
              aria-expanded={voicePanelOpen}
              onClick={() => setVoicePanelOpen((prev) => !prev)}
            >
              自定义音色：{resolveVoiceSummary(voice)}
            </Button>

            <Collapse expanded={voicePanelOpen && !active}>
              <Paper withBorder radius="md" p="sm" className="voice-panel">
                <Stack gap="xs">
                  <Group justify="space-between" gap="xs">
                    <Text size="xs" fw={600}>快捷预设（百炼 CosyVoice v3）</Text>
                    {voice.trim() && (
                      <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setVoice('')}>
                        恢复默认
                      </Button>
                    )}
                  </Group>
                  <div className="voice-grid">
                    {VOICE_PRESETS.map((preset) => {
                      const selected = voice.trim() === preset.id;
                      return (
                        <Button
                          key={preset.id || 'default'}
                          size="compact-xs"
                          variant={selected ? 'filled' : 'default'}
                          color={selected ? 'teal' : 'gray'}
                          onClick={() => setVoice(preset.id)}
                          title={`${preset.label}（${preset.desc}）`}
                        >
                          {preset.id ? `${preset.label}·${preset.desc}` : preset.label}
                        </Button>
                      );
                    })}
                  </div>
                  <TextInput
                    label="自定义音色 ID"
                    description="可直接输入任意供应商或声音复刻的音色标识（留空则使用服务端默认）"
                    placeholder="例如：longyingmu_v3"
                    maxLength={128}
                    value={voice}
                    disabled={active}
                    onChange={(event) => setVoice(event.currentTarget.value)}
                  />
                </Stack>
              </Paper>
            </Collapse>

            {call.error && <Alert color="red" role="alert">{call.error}</Alert>}
            {phase === 'inCall' && call.audioBlocked && (
              <Alert color="yellow" role="status">
                <Stack gap="xs">
                  <Text size="sm">浏览器阻止了远端语音自动播放。</Text>
                  <Button size="xs" variant="default" onClick={call.resumeAudio}>播放远端语音</Button>
                </Stack>
              </Alert>
            )}
            <Accordion variant="contained" value={openSettings} onChange={setOpenSettings}>
              <Accordion.Item value="script">
                <Accordion.Control>话术设置</Accordion.Control>
                <Accordion.Panel>
                  <Stack gap="xs">
                    <Text c="dimmed" size="sm">留空时使用服务端默认话术。</Text>
                    <Textarea label="开场问候语" rows={2} value={greeting} disabled={active} onChange={(event) => setGreeting(event.target.value)} />
                    <Textarea label="系统提示词" rows={4} value={systemPrompt} disabled={active} onChange={(event) => setSystemPrompt(event.target.value)} />
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
            </Accordion>
          </Stack>
        </Paper>

        <Paper component="section" withBorder radius="lg" aria-labelledby="transcript-title">
          <Group className="transcript-heading" justify="space-between" gap="xs" px="lg" py="md">
            <Title order={2} id="transcript-title" size="h4">实时字幕</Title>
            {call.roomName && <Text className="room-name" c="dimmed" size="xs">{call.roomName}</Text>}
          </Group>
          <ScrollArea
            className="transcript-log"
            viewportRef={transcriptLog}
            viewportProps={{ role: 'log', 'aria-label': '实时对话字幕', tabIndex: 0 }}
          >
            <Stack gap="sm" p="lg">
              {transcripts.size === 0 && (
                <Text className="empty" c="dimmed" ta="center" size="sm">{active ? '等待语音字幕…' : '通话字幕将在这里显示。'}</Text>
              )}
              {Array.from(transcripts.values(), ({ key, caller, text, final }) => (
                <div className={`message${caller ? ' message--caller' : ''}`} key={key}>
                  <Text c="dimmed" size="xs" mb={4}>{caller ? '用户' : 'AI 语音助手'}</Text>
                  <Text className={`bubble${!final && active ? ' bubble--partial' : ''}`}>{text}</Text>
                </div>
              ))}
            </Stack>
          </ScrollArea>
        </Paper>
      </div>
      <div ref={call.audioHost} hidden />
    </main>
  );
}
