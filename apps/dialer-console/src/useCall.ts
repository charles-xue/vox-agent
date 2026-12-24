import { useEffect, useRef, useState } from 'react';
import { createLocalAudioTrack, Room, RoomEvent, Track, TrackEvent } from 'livekit-client';
import type { LocalAudioTrack, RemoteTrack } from 'livekit-client';
import { requestCall } from './api';
import type { CallScript } from './api';
import { receiveTranscripts, upsertTranscript } from './transcripts';
import type { Transcript } from './transcripts';

type Phase = 'idle' | 'connecting' | 'inCall' | 'ended' | 'error';

type Call = {
  room: Room;
  controller: AbortController;
  audioContext?: AudioContext;
  audioElements: Map<RemoteTrack, HTMLMediaElement>;
  microphone?: LocalAudioTrack;
  joined: boolean;
  started: boolean;
};

function releaseCall(call: Call) {
  call.controller.abort();
  call.microphone?.stop();
  for (const [track, element] of call.audioElements) {
    track.detach(element);
    element.remove();
  }
  call.audioElements.clear();
  void call.room.dispose()
    .finally(() => call.audioContext?.close())
    .catch((error) => console.warn('释放通话资源失败', error));
}

function microphoneError(error: unknown) {
  const name = error instanceof Error ? error.name : '';
  switch (name) {
    case 'NotAllowedError':
    case 'PermissionDeniedError':
      return '麦克风权限被拒绝，请在浏览器的站点设置中允许使用麦克风。';
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      return '找不到麦克风，请连接音频输入设备后重试。';
    case 'NotReadableError':
    case 'TrackStartError':
      return '无法读取麦克风，请检查系统麦克风设置和设备占用情况。';
    default:
      return '无法启用麦克风，请检查浏览器权限和音频输入设备。';
  }
}

export function useCall() {
  const active = useRef<Call | null>(null);
  const audioHost = useRef<HTMLDivElement>(null);
  const [phase, setPhase] = useState<Phase>('idle');
  const [roomName, setRoomName] = useState('');
  const [startedAt, setStartedAt] = useState(0);
  const [error, setError] = useState('');
  const [muted, setMuted] = useState(false);
  const [changingMute, setChangingMute] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [transcripts, setTranscripts] = useState(() => new Map<string, Transcript>());

  useEffect(() => () => {
    const call = active.current;
    active.current = null;
    if (call) releaseCall(call);
  }, []);

  function finish(call: Call, nextPhase: 'ended' | 'error', message = '') {
    if (active.current !== call) return;
    active.current = null;
    releaseCall(call);
    setPhase(nextPhase);
    setError(message);
    setAudioBlocked(false);
    setChangingMute(false);
    setMuted(false);
  }

  async function unlockAudio(call: Call) {
    try {
      // 在点击事件处理中先启动两项操作，再等待它们完成。
      await Promise.all([call.room.startAudio(), call.audioContext?.resume()]);
      if (active.current === call) setAudioBlocked(!call.room.canPlaybackAudio);
    } catch {
      if (active.current === call) setAudioBlocked(true);
    }
  }

  async function start(script: CallScript) {
    if (active.current) return;
    setPhase('connecting');
    setRoomName('');
    setError('');
    setTranscripts(new Map());

    if (!navigator.mediaDevices?.getUserMedia) {
      setError('当前页面无法使用麦克风，请通过本机地址或 HTTPS 打开控制台。');
      setPhase('error');
      return;
    }

    // 保存音频上下文的引用，以便在房间连接前也能关闭它。
    let audioContext: AudioContext | undefined;
    try {
      if (typeof AudioContext === 'function') audioContext = new AudioContext();
    } catch {
      // 缺少 Web Audio 支持时，浏览器仍可通过挂载的音频元素播放。
    }
    const room = new Room(audioContext ? { webAudioMix: { audioContext } } : undefined);
    const call: Call = { room, controller: new AbortController(), audioContext, audioElements: new Map(), joined: false, started: false };
    active.current = call;
    const { signal } = call.controller;

    room.on(RoomEvent.TrackSubscribed, (track) => {
      if (active.current !== call || track.kind !== Track.Kind.Audio || call.audioElements.has(track)) return;
      const element = track.attach();
      call.audioElements.set(track, element);
      audioHost.current?.append(element);
    });
    room.on(RoomEvent.TrackUnsubscribed, (track) => {
      if (track.kind !== Track.Kind.Audio) return;
      const element = call.audioElements.get(track);
      if (element) {
        track.detach(element);
        element.remove();
        call.audioElements.delete(track);
      }
    });
    room.on(RoomEvent.AudioPlaybackStatusChanged, (canPlay) => {
      if (active.current === call) setAudioBlocked(!canPlay);
    });
    room.on(RoomEvent.Disconnected, () => {
      if (call.started) finish(call, 'ended');
      else if (call.joined) finish(call, 'error', 'LiveKit 房间已断开，请重试。');
    });
    receiveTranscripts(room, signal, (segment) => setTranscripts((current) => upsertTranscript(current, segment)));

    void unlockAudio(call);

    try {
      const microphone = await createLocalAudioTrack({ echoCancellation: true, noiseSuppression: true })
        .catch((failure: unknown) => { throw new Error(microphoneError(failure)); });
      if (signal.aborted) {
        microphone.stop();
        return;
      }
      call.microphone = microphone;
      microphone.on(TrackEvent.Ended, () => finish(call, 'error', '麦克风已断开，请检查设备后重试。'));

      const credentials = await requestCall(script, signal);
      if (signal.aborted) return;

      await room.connect(credentials.livekitUrl, credentials.token).catch(() => {
        throw new Error('无法连接 LiveKit 房间，请确认 LiveKit 已启动并检查网络连接。');
      });
      if (signal.aborted) return;
      call.joined = true;

      await room.localParticipant.publishTrack(microphone, { source: Track.Source.Microphone }).catch(() => {
        throw new Error('无法向房间发布麦克风音频，请重试。');
      });
      if (signal.aborted) return;
      call.started = true;
      setRoomName(credentials.roomName);
      setStartedAt(Date.now());
      setPhase('inCall');
    } catch (failure) {
      finish(call, 'error', failure instanceof Error ? failure.message : '呼叫失败，请重试。');
    }
  }

  async function toggleMute() {
    const call = active.current;
    const microphone = call?.microphone;
    if (!call || !call.started || !microphone || changingMute) return;
    setChangingMute(true);
    setError('');
    try {
      await (microphone.isMuted ? microphone.unmute() : microphone.mute());
    } catch {
      if (active.current === call) setError('切换麦克风静音失败，请重试。');
    } finally {
      if (active.current === call) {
        setMuted(microphone.isMuted);
        setChangingMute(false);
      }
    }
  }

  return {
    phase, roomName, startedAt, muted, changingMute, error, audioBlocked, audioHost, transcripts,
    start, toggleMute,
    hangUp: () => { if (active.current) finish(active.current, 'ended'); },
    resumeAudio: () => { if (active.current) void unlockAudio(active.current); },
  };
}
